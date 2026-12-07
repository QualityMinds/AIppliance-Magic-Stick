import {test,type Browser,type Page} from '@playwright/test';
import type {GpuSharingRequest,GpuSharingState,HardwareGpuDevice,ModelsPayload,ModelActivation} from '@magicstick/dashboard-contracts';
import {MagicStickApi} from '@magicstick/dashboard-api-client';
import {join,dirname} from 'node:path';
import {mkdir} from 'node:fs/promises';
import {loadLabConfig,type GpuModelFixture,type RuntimeModelFixture} from './config.ts';
import {LiveFoundation} from './live-foundation.ts';
import {ResourceJournal,newRunId} from './journal.ts';
import {BorrowedSharing,canonical,SharingWriteRejected,type Provider,type SharingAdapter} from './borrowed-sharing.ts';
import {requireGpuProfile} from '../profiles/gpu-p0.ts';
import {HarnessError,requireSafe,atStage} from './errors.ts';
import {poll,currentReady} from './poll.ts';
import {InferenceProbe} from './inference.ts';
import {activation,fixtureIsAdvertised,ModelCreateRejected,OwnedModelClient,ownedRuntimePods} from './owned-model.ts';
import {selectedKvCacheOptions} from '@magicstick/dashboard-core';
import type {KubeObject} from './observer.ts';
import {openInferenceSession,type ExactDashboardRequest} from './auth.ts';
import {privateDirectory,readPrivate,writePrivate} from './private-files.ts';
import {waitModelStopped} from './model-stop.ts';
import {gpuSlotCapacity} from './model-ui.ts';
import {runtimeDiagnostic} from './runtime-diagnostic.ts';
import {AdministrationApi} from './administration-api.ts';
import {gpuFixtureEstimateBody,sizedGpuFixture} from './gpu-fixture.ts';
import {withCleanup} from './run-lifecycle.ts';

export interface GpuCreated {client:OwnedModelClient;fixture:RuntimeModelFixture;uid:string;generation:number}
type Container = {name:string;image:string;args?:string[];env?:Array<{name:string;value?:string}>;
  resources?:{requests?:Record<string,string>;limits?:Record<string,string>;claims?:Array<{name:string}>}};
export const podSpec = (pod:KubeObject) => pod.spec as {nodeName?:string;runtimeClassName?:string;nodeSelector?:Record<string,string>;
  containers?:Container[];resourceClaims?:Array<{name:string;resourceClaimName?:string}>};
export const unfinishedJob = (job:KubeObject) => !job.status?.conditions?.some(condition=>
  ['Complete','Failed'].includes(condition.type ?? '') && condition.status === 'True');

/** KubeAI replica counters can still describe an old Ready Pod during a
 * parameter rollout. Accept only one non-terminating Ready runtime whose
 * observed configuration matches the current saved intent. Keep terminating
 * Pods in the ownership inventory so teardown and convergence cannot mistake
 * their continued presence for completed deletion. These mappings assert the
 * existing Magic Stick runtime contract; they are not a new launch policy. */
export function runtimePodConverged(pods:KubeObject[],item:ModelActivation|undefined):boolean {
  if(item?.spec?.local?.gpuDeployment === 'replicated') {
    const devices=item.spec.local.gpuDevices as Array<{uuid:string}>,instances=item.status?.replication?.instances ?? [];
    return Array.isArray(devices) && devices.length >= 2 && pods.length === devices.length && instances.length === devices.length && devices.every(d=>{
      const instance=instances.find(i=>i.uuid === d.uuid && i.phase === 'Ready');
      const matches=pods.filter(p=>p.metadata.labels?.['appliance.magicstick.dev/activation-uid'] === item.metadata?.uid &&
        p.metadata.ownerReferences?.some(o=>o.kind === 'Model' && o.controller && o.uid === instance?.modelUid && o.name === instance?.name));
      return matches.length === 1 && runtimePodConverged(matches,{...item,spec:{...item.spec,local:{...item.spec!.local,gpuDeployment:'single'}}});
    });
  }
  if(pods.length !== 1 || !item?.spec?.local) return false;
  const pod=pods[0]!,local=item.spec.local;
  if(pod.metadata.deletionTimestamp || pod.status?.phase !== 'Running' ||
    !pod.status.conditions?.some(c=>c.type === 'Ready' && c.status === 'True')) return false;
  const engine=local.engine,runtime=podSpec(pod).containers?.find(c=>c.name === 'server');
  if(!runtime) return false;
  const env=Object.fromEntries((runtime.env ?? []).map(e=>[e.name,e.value]));
  if(env.MAGICSTICK_ENGINE !== engine || env.MAGICSTICK_COMPUTE_TARGET !== local.computeTarget ||
    Object.entries(local.env ?? {}).some(([name,value])=>env[name] !== value)) return false;
  if(engine === 'OLlama') return env.OLLAMA_CONTEXT_LENGTH === String(local.contextWindow) &&
    env.OLLAMA_NUM_PARALLEL === String(local.maxNumSeqs) && (!local.kvCacheType || env.OLLAMA_KV_CACHE_TYPE === local.kvCacheType);
  if(engine === 'VLLM') return runtime.args?.includes(`--max-model-len=${local.contextWindow}`) === true &&
    runtime.args.includes(`--max-num-seqs=${local.maxNumSeqs}`) && (!local.kvCacheType || runtime.args.includes(`--kv-cache-dtype=${local.kvCacheType}`));
  return false;
}

/** Playwright starts a new worker after a failed test, even with retries=0.
 * Never overwrite the previous worker's ownership or restore receipts. A new
 * worker gets a separate journal; a surviving Lease/resource still blocks it. */
export async function gpuWorkerJournal(root:string,workerIndex:number,targetUid:string,freshScenario=false) {
  requireSafe(Number.isSafeInteger(workerIndex) && workerIndex >= 0 && workerIndex <= 64,'CONFIG');
  if(freshScenario) {
    // A successful test does not restart its Playwright worker. Reserve a new
    // bounded recovery slot for every scenario, not only after worker failure.
    // Keep the established flat worker paths readable by automatic recovery.
    await privateDirectory(root);
    for(let slot=1;slot<=64;slot++) {
      const directory=join(root,`worker-${slot}`);
      try{await mkdir(directory,{mode:0o700});}
      catch(error){if((error as NodeJS.ErrnoException).code==='EEXIST'){await privateDirectory(directory);continue;}throw error;}
      return {directory,journal:await ResourceJournal.create(join(directory,'journal.json'),newRunId(),targetUid)};
    }
    throw new HarnessError('CONFIG','Failed');
  }
  const directory=workerIndex === 0 ? root : join(root,`worker-${workerIndex}`);
  await privateDirectory(directory);
  const journal=workerIndex === 0 ? await ResourceJournal.resume(join(directory,'journal.json'),targetUid) :
    await ResourceJournal.create(join(directory,'journal.json'),newRunId(),targetUid);
  return {directory,journal};
}

/** Read-only, independently observed backend evidence; Ready intent alone is
 * never sufficient. No exec/log permission is needed by the observer. */
export class GpuScenario {
  readonly config;
  readonly inference:InferenceProbe;
  readonly sharing:BorrowedSharing;
  readonly originalModels:Array<{name:string;uid:string;generation:number;spec:unknown}>;
  readonly live:LiveFoundation;
  readonly allowed:ExactDashboardRequest[];
  readonly directory:string;
  private fixtureBudgets=new Map<string,GpuModelFixture>();
  private constructor(live:LiveFoundation,sharing:BorrowedSharing,inference:InferenceProbe,
    allowed:ExactDashboardRequest[],directory:string) {
    this.live=live;this.allowed=allowed;this.directory=directory;
    this.config = live.config; this.sharing = sharing; this.inference = inference;
    this.originalModels = live.snapshot.models.activations.map(item => ({name:item.metadata!.name!,uid:item.metadata!.uid!,
      generation:item.metadata!.generation!,spec:structuredClone(item.spec)}));
    // Restoration participates in the foundation teardown. A busy validation
    // Job or failed backend check must not skip key cleanup, heartbeat shutdown
    // and the durable CLEANUP fence.
    live.registerRestoration(()=>this.restore());
  }
  static async open(browser:Browser,workerIndex=0) {
    requireSafe(process.env.REGRESSION_CONFIG && process.env.REGRESSION_RUN_DIR,'CONFIG');
    const config = await loadLabConfig(process.env.REGRESSION_CONFIG); requireGpuProfile(config);
    const {directory,journal} = await gpuWorkerJournal(process.env.REGRESSION_RUN_DIR,workerIndex,config.expected.applianceUid,true);
    const allowed:ExactDashboardRequest[] = []; let live:LiveFoundation | undefined;
    live = await LiveFoundation.open(browser,config,journal,{inferenceOrigin:config.inferenceUrl,
      allowedDashboardRequests:()=>allowed,assertMutationAllowed:async () => {
      requireSafe(live,'LOCK_LOST'); await live.guard();
    }});
    try {
      // Like the CPU workflow, establish the real LiteLLM edge SSO session
      // before creating a key or borrowing settings. A dashboard session alone
      // is not proof of authenticated access to the separate inference route.
      await openInferenceSession(live.context,config.inferenceUrl!,config.loginTimeoutMs);
      const sharing = await BorrowedSharing.create(join(directory,'gpu-sharing.json'),{
        runId:journal.runId,targetUid:config.expected.applianceUid,nodeName:config.gpu!.nodeName,nodeUid:config.gpu!.nodeUid,
      },sharingAdapter(live),live.guard);
      const key = await live.createKey('gpu-key');
      const scenario = new GpuScenario(live,sharing,new InferenceProbe(live.context.request,config.inferenceUrl!,key.secret,120_000),allowed,directory);
      await scenario.inventory();
      const activeJobs = [...await live.observer.list('jobs','ai'),...await live.observer.list('jobs',config.expected.applianceNamespace)];
      requireSafe(!activeJobs.some(unfinishedJob),'BUSY');
      await writePrivate(join(directory,'gpu-baseline.json'),{version:1,runId:journal.runId,
        applianceUid:config.expected.applianceUid,nodeUid:config.gpu!.nodeUid,bootId:config.gpu!.bootId,models:scenario.originalModels},true);
      for (const provider of ['amd','nvidia'] as const) if(config.gpu!.devices[provider])await atStage('gpu-backend',()=>sharing.borrow(provider));
      return scenario;
    } catch (error) {await live.close(); throw error;}
  }
  static async recover(browser:Browser,journalPath:string) {
    requireSafe(process.env.REGRESSION_CONFIG,'CONFIG');const config=await loadLabConfig(process.env.REGRESSION_CONFIG);requireGpuProfile(config);
    const journal=await ResourceJournal.resume(journalPath,config.expected.applianceUid),directory=dirname(journalPath);
    const baseline=JSON.parse(await readPrivate(join(directory,'gpu-baseline.json'))) as {version:number;runId:string;applianceUid:string;
      nodeUid:string;bootId:string;models:Array<{name:string;uid:string;generation:number;spec:unknown}>};
    requireSafe(baseline.version === 1 && baseline.runId === journal.runId && baseline.applianceUid === config.expected.applianceUid &&
      baseline.nodeUid === config.gpu!.nodeUid && baseline.bootId === config.gpu!.bootId && Array.isArray(baseline.models) && baseline.models.length <= 64 &&
      baseline.models.every(m=>typeof m.name === 'string' && /^[a-z0-9][a-z0-9-]{0,62}$/.test(m.name) && typeof m.uid === 'string' &&
        Number.isSafeInteger(m.generation) && m.generation > 0 && m.spec && typeof m.spec === 'object'),'OWNERSHIP');
    const live=await LiveFoundation.recover(browser,config,journal);
    try {
      const sharing=await BorrowedSharing.resume(join(directory,'gpu-sharing.json'),{runId:journal.runId,targetUid:config.expected.applianceUid,
        nodeName:config.gpu!.nodeName,nodeUid:config.gpu!.nodeUid},sharingAdapter(live),live.guard);
      // No inference credential is needed for recovery; it can only clean and
      // restore. The dummy key never leaves memory or performs a request.
      const result=new GpuScenario(live,sharing,new InferenceProbe(live.context.request,config.inferenceUrl!,'sk-recovery-unused'),[],directory);
      result.originalModels.splice(0,result.originalModels.length,...baseline.models);
      await result.inventory();return result;
    } catch(error) {await live.context.close();throw error;}
  }
  async inventory() {
    await this.live.guard();
    const [status,nodes] = await Promise.all([this.live.api.status(),this.live.observer.list('nodes')]);
    const gpu = this.config.gpu!,node = nodes.find(item=>item.metadata.uid === gpu.nodeUid);
    requireSafe(node?.metadata.name === gpu.nodeName && node.status?.nodeInfo?.bootID === gpu.bootId,'IDENTITY');
    const devices = Object.values(status.hardwareOperators ?? {}).flatMap(operator=>operator.devices ?? []);
    for (const provider of ['amd','nvidia'] as const) {
      const pinned = gpu.devices[provider];if(!pinned)continue;
      const matches = devices.filter(device=>device.id === pinned.id);
      requireSafe(matches.length === 1 && matches[0]!.vendor === provider && matches[0]!.pciAddress === pinned.pciAddress &&
        matches[0]!.nodeUid === gpu.nodeUid && matches[0]!.node === gpu.nodeName && matches[0]!.bootId === gpu.bootId,'IDENTITY');
    }
    return {status,node,devices};
  }
  async state(provider:Provider) {
    requireSafe(this.config.gpu?.devices[provider],'PREREQUISITE');
    const states = (await this.live.api.gpuSharing()).providers.filter(item=>item.provider === provider);
    requireSafe(states.length === 1 && states[0]!.nodeUid === this.config.gpu!.nodeUid,'IDENTITY'); return states[0]!;
  }
  async transition(provider:Provider,mode:GpuSharingState['mode'],count=2,allocationBackend:'dra'|'device-plugin'='device-plugin') {
    await this.inventory();
    for (let attempt=0;attempt<3;attempt++) {
      try {await this.sharing.change(provider,mode,count,allocationBackend); break;}
      catch (error) {if (!(error instanceof SharingWriteRejected) || error.httpStatus !== 409 || attempt === 2) throw error;}
    }
    return this.waitBackend(provider,mode,count,allocationBackend);
  }
  async waitBackend(provider:Provider,mode:GpuSharingState['mode'],count=2,allocationBackend:'dra'|'device-plugin'='device-plugin',unmanagedDefaults=false) {
    const physicalCount=await this.physicalCount(provider);
    const state = await poll(async () => {
      await this.live.guard(); const current = await this.state(provider);
      const node = await this.live.observer.get('nodes',undefined,this.config.gpu!.nodeName);
      requireSafe(node.metadata.uid === this.config.gpu!.nodeUid && node.status?.nodeInfo?.bootID === this.config.gpu!.bootId,'IDENTITY');
      const expected = mode === 'exclusive' ? 1 : count;
      let backend = false;
      if (provider === 'nvidia' && allocationBackend === 'dra') backend = current.backend === 'dra' &&
        node.metadata.labels?.['appliance.magicstick.dev/nvidia-dra-ready'] === 'true' && !Number(node.status?.allocatable?.['nvidia.com/gpu']);
      else if (provider === 'nvidia') backend = Number(node.status?.allocatable?.['nvidia.com/gpu']) === gpuSlotCapacity(physicalCount,mode,count) &&
        (node.metadata.labels?.['nvidia.com/device-plugin.config'] === (mode === 'exclusive' ? 'magicstick-exclusive' : `magicstick-shared-${count}`) ||
          unmanagedDefaults && !node.metadata.labels?.['nvidia.com/device-plugin.config']) &&
        Number(node.metadata.labels?.['nvidia.com/gpu.replicas'] ?? 1) === expected;
      else if (mode === 'exclusive') backend = Number(node.status?.allocatable?.['amd.com/gpu']) === 1;
      else {
        const [slices,claims] = await Promise.all([this.live.observer.list('resourceslices.resource.k8s.io'),
          this.live.observer.list('resourceclaims.resource.k8s.io','ai')]);
        const claim = claims.find(item=>item.metadata.name === current.claimName);
        backend = Boolean(current.device?.pciAddress === this.config.gpu!.devices.amd!.pciAddress && claim?.metadata.uid &&
          claim.metadata.annotations?.['appliance.magicstick.dev/node-uid'] === this.config.gpu!.nodeUid &&
          claim.metadata.annotations?.['appliance.magicstick.dev/gpu-identity'] && slices.some(slice => {
            const spec = slice.spec as {driver?:string;pool?:{name?:string};devices?:Array<{name:string;attributes?:Record<string,{string?:string}>}>};
            return spec?.driver === 'gpu.amd.com' && spec.pool?.name === this.config.gpu!.nodeName && spec.devices?.some(device =>
              device.name === current.device?.name && device.attributes?.['resource.kubernetes.io/pciBusID']?.string === this.config.gpu!.devices.amd!.pciAddress);
          }));
      }
      const models = await this.live.api.models();
      const target = models.computeTargets.targets.find(item=>item.id === `${provider}-gpu`);
      return {current,backend,slots:target?.slots,physicalCount};
    },value => value.current.phase === 'Ready' && value.current.mode === mode && value.current.maxModels === count &&
      (!unmanagedDefaults || !value.current.managed) && value.backend && value.slots?.total === (mode === 'exclusive' ? 1 : count) * value.physicalCount,
    {timeoutMs:600_000,intervalMs:1000,stage:'gpu-backend'});
    return state.current;
  }
  async physicalCount(provider:Provider) {
    const {devices,node}=await this.inventory();
    const cards=devices.filter(device=>device.vendor===provider && device.nodeUid===this.config.gpu!.nodeUid),count=cards.length;
    requireSafe(count>0,'CAPABILITY');
    requireSafe(cards.every(card=>typeof card.id==='string' && card.id.length>0) && new Set(cards.map(card=>card.id)).size===count,'IDENTITY');
    const advertised=node!.metadata.labels?.['nvidia.com/gpu.count'];
    if(provider==='nvidia' && advertised!==undefined)requireSafe(Number(advertised)===count,'IDENTITY');
    // The current AMD lab adapter borrows one physical shared claim. Multiple
    // AMD cards need their own profile; never invent a one-card NVIDIA node.
    if(provider==='amd')requireSafe(count===1,'PREREQUISITE');
    return count;
  }
  async slotCapacity(provider:Provider) {
    const state=await this.state(provider);
    return gpuSlotCapacity(await this.physicalCount(provider),state.mode,state.maxModels);
  }
  async create(label:string,fixture:RuntimeModelFixture,allowMemoryRisk=false) {
    await this.inventory(); fixtureIsAdvertised(await this.live.api.models(),fixture);
    if(fixture.computeTarget!=='cpu'&&fixture.automaticSizing) {
      const body=gpuFixtureEstimateBody(fixture),key=canonical(body);
      let sized=this.fixtureBudgets.get(key);
      if(!sized) {
        const api=new AdministrationApi(this.live.context.request,this.config.dashboardUrl,this.config.requestTimeoutMs,this.live.guard);
        sized=await atStage('model-estimate',async()=>sizedGpuFixture(fixture as GpuModelFixture,
          await api.write({method:'POST',path:'/api/models/estimate-memory',body},()=>api.api.estimateMemory(body))));
        this.fixtureBudgets.set(key,sized);
      }
      fixture={...sized};
    }
    const created = await this.live.createModel(label,this.live.journal,fixture,{allowMemoryRisk});
    return {...created,fixture};
  }
  async ready(model:GpuCreated) {
    let state:Awaited<ReturnType<LiveFoundation['modelState']>>;
    try {state = await poll(async()=>{
      const value=await this.live.modelState(model.client,model.uid);
      if(value.item?.metadata?.generation === model.generation && value.item.status?.observedGeneration === model.generation &&
        ['Degraded','Failed'].includes(value.item.status.phase ?? '')) throw new HarnessError('CAPABILITY','Failed','model-ready');
      return value;
    },value => value.item?.metadata?.generation === model.generation &&
      value.item.spec?.enabled === true && value.item.status?.phase === 'Ready' && value.item.status.observedGeneration === model.generation &&
      currentReady(value.observed ?? {},model.uid,model.generation) &&
      runtimePodConverged(value.pods,value.item) &&
      value.models.models?.some(item=>item.id === model.client.name) === true,
    {timeoutMs:900_000,intervalMs:1000,stage:'model-ready'});}
    catch(error) {await this.runtimeFailure(model,'model-ready',error);throw error;}
    const filename=join(this.directory,`runtime-${model.client.name}.json`);
    await writePrivate(filename,{version:1,runId:this.live.journal.runId,engine:model.fixture.engine,
      target:model.fixture.computeTarget,generation:model.generation,phase:state.item?.status?.phase,stage:'ready-observed'});
    try {await this.binding(model,state.pods);}
    catch(error) {
      await this.runtimeFailure(model,'gpu-binding',error);
      if(error instanceof HarnessError && error.code === 'CAPABILITY') throw new HarnessError('CAPABILITY','Failed','gpu-binding');throw error;
    }
    await writePrivate(filename,{version:1,runId:this.live.journal.runId,engine:model.fixture.engine,
      target:model.fixture.computeTarget,generation:model.generation,stage:'binding-observed'});
    try {await this.inference.chat(model.client.name,undefined,8,
      async result=>writePrivate(filename,{version:1,runId:this.live.journal.runId,engine:model.fixture.engine,
        target:model.fixture.computeTarget,generation:model.generation,stage:'inference-response',...result}));}
    catch(error) {
      // Bounded product logs stay private; no prompts, bodies or credentials are
      // serialized by the safe reporter. Capture before owned-resource teardown.
      await this.runtimeFailure(model,'model-inference',error,false);
      if(error instanceof HarnessError && error.code === 'API') throw new HarnessError('API','Failed','model-inference');throw error;
    }
    await writePrivate(filename,{version:1,runId:this.live.journal.runId,engine:model.fixture.engine,
      target:model.fixture.computeTarget,generation:model.generation,stage:'inference-passed'});
    return state;
  }
  private async runtimeFailure(model:GpuCreated,stage:'model-ready'|'gpu-binding'|'model-inference',error:unknown,recordStage=true) {
    if(recordStage) await writePrivate(join(this.directory,`runtime-${model.client.name}.json`),{
      version:1,runId:this.live.journal.runId,engine:model.fixture.engine,target:model.fixture.computeTarget,
      generation:model.generation,stage,reason:error instanceof HarnessError ? error.code : 'UNEXPECTED'}).catch(()=>{});
    // Snapshot current/previous output before cleanup, using only the bounded
    // authenticated product API. Keep native logs private; extract fixed wrapper
    // reason fields into the independently identity-checked structural evidence.
    let logs:Awaited<ReturnType<OwnedModelClient['logs']>>|undefined;
    try {logs=await model.client.logs();await writePrivate(join(this.directory,`logs-${model.client.name}.json`),logs);}catch{}
    try {
      const state=await this.live.modelState(model.client,model.uid);
      if(state.item)await test.info().attach('magicstick-runtime-diagnostic',{contentType:'application/json',
        body:Buffer.from(JSON.stringify(runtimeDiagnostic(state.item,state.pods,model.uid,model.generation,logs)))});
    }catch{/* Diagnostic collection must never replace the primary failure. */}
  }
  /** ENG-03: exercise the declared result even when the ordinary Auto lifecycle passed. */
  async verifyNvidiaFp8(fixture:GpuModelFixture) {
    const target=(await this.live.api.models()).computeTargets.targets.find(t=>t.id==='nvidia-gpu');
    const selection=fixture.gpuDevices ?? [];
    const option=selectedKvCacheOptions(target?.kvCacheTypes?.VLLM ?? [],selection).find(o=>o.value==='fp8');
    requireSafe(option && Array.isArray(option.deviceChecks),'CAPABILITY');
    requireSafe(!option.unavailableReason || option.unavailableReason!==option.unknownSelectionReason,'PREREQUISITE');
    const fp8={...fixture,kvCacheType:'fp8'};
    if (!option.unavailableReason) {
      const model=await this.create('kv-fp8',fp8);
      await withCleanup(async()=>{
        const state=await this.ready(model);
        requireSafe(state.item?.status?.requestedKvCacheType==='fp8' && state.item.status.effectiveKvCacheType==='fp8','CAPABILITY');
      },()=>this.remove(model));
      return;
    }
    const suffix='kv-reject', name=this.live.journal.prefix+suffix;
    const absent=async()=>{
      await this.live.guard();
      const [activation,models,pods]=await Promise.all([this.live.cleaner.find(name),
        this.live.observer.list('models.kubeai.org','ai'),this.live.observer.list('pods','ai')]);
      requireSafe(!activation && !models.some(m=>m.metadata.name===name) && !ownedRuntimePods(pods,name).length,'CLEANUP');
    };
    await absent();
    let created;
    try {created=await this.live.createModel(suffix,this.live.journal,fp8,{expectedKvReason:option.unavailableReason});}
    catch (e) {
      requireSafe(e instanceof ModelCreateRejected && e.httpStatus===409 && e.expectedKvRejection,'API');
      await absent(); return;
    }
    // If a regression admitted it, clean only the journaled object; never report success.
    await this.remove({...created,fixture:fp8});
    throw new HarnessError('API','Failed','model-create');
  }
  async binding(model:GpuCreated,pods:KubeObject[]) {
    const ready = pods.filter(pod=>!pod.metadata.deletionTimestamp && pod.status?.phase === 'Running' &&
      pod.status.conditions?.some(condition=>condition.type === 'Ready' && condition.status === 'True'));
    const fixture=model.fixture as GpuModelFixture;
    if(fixture.gpuDeployment === 'replicated') {
      const selected=fixture.gpuDevices;
      requireSafe(selected?.length && ready.length === selected.length,'CAPABILITY');
      const seen=new Set<string>();
      for(const pod of ready) {
        const owner=pod.metadata.ownerReferences?.find(o=>o.kind === 'Model' && o.controller);
        requireSafe(owner?.name && owner.uid,'OWNERSHIP');
        const child=await this.live.observer.get('models.kubeai.org','ai',owner.name);
        requireSafe(child.metadata.uid === owner.uid && child.metadata.labels?.['appliance.magicstick.dev/activation-uid'] === model.uid &&
          child.metadata.annotations?.['appliance.magicstick.dev/activation-generation'] === String(model.generation),'OWNERSHIP');
        const uuid=child.metadata.annotations?.['appliance.magicstick.dev/replica-gpu'];
        const selection=selected.find(d=>d.uuid === uuid);requireSafe(selection && !seen.has(selection.uuid),'CAPABILITY');seen.add(selection.uuid);
        const runtime=podSpec(pod).containers?.find(c=>c.name === 'server');
        const env=Object.fromEntries((runtime?.env ?? []).map(e=>[e.name,e.value]));
        requireSafe(env.MAGICSTICK_GPU_COUNT === '1' && env.MAGICSTICK_GPU_UUIDS === selection.uuid &&
          !env.MAGICSTICK_VLLM_PARALLELISM && runtime?.resources?.requests?.memory === `${fixture.systemMemoryMi}Mi` &&
          runtime.resources.limits?.memory === `${fixture.systemMemoryMi}Mi` &&
          (fixture.engine !== 'OLlama' || env.OLLAMA_SCHED_SPREAD === 'false'),'CAPABILITY');
        await this.binding({...model,fixture:{...fixture,gpuDeployment:undefined,gpuDevices:[selection]}},[pod]);
      }
      return;
    }
    requireSafe(ready.length === 1,'CAPABILITY'); const pod = ready[0]!,spec = podSpec(pod);
    requireSafe(spec.nodeName === this.config.gpu!.nodeName && Array.isArray(spec.containers),'CAPABILITY');
    const gpu = model.fixture.computeTarget !== 'cpu';
    if (!gpu) {requireSafe(spec.containers.every(c=>!c.resources?.limits?.['amd.com/gpu'] && !c.resources?.limits?.['nvidia.com/gpu']) &&
      !spec.resourceClaims?.length,'CAPABILITY'); return;}
    const provider = model.fixture.computeTarget === 'amd-gpu' ? 'amd' : 'nvidia',sharing = await this.state(provider);
    const limits = spec.containers.map(container=>container.resources?.limits ?? {});
    requireSafe(limits.every(value=>!value[`${provider === 'amd' ? 'nvidia' : 'amd'}.com/gpu`]),'CAPABILITY');
    if (provider === 'amd' && sharing.mode === 'shared') {
      requireSafe(spec.resourceClaims?.some(claim=>claim.resourceClaimName === sharing.claimName) &&
        spec.containers.some(container=>container.resources?.claims?.some(claim=>claim.name === 'gpu')) &&
        limits.every(value=>!value['amd.com/gpu'] && !value['appliance.magicstick.dev/amd-dra']),'CAPABILITY');
      const claim = await this.live.observer.get('resourceclaims.resource.k8s.io','ai',sharing.claimName);
      const results = (claim.status?.allocation?.devices as {results?:Array<{driver:string;pool:string;device:string}>})?.results;
      requireSafe(results?.length === 1 && results[0]!.driver === 'gpu.amd.com' && results[0]!.pool === this.config.gpu!.nodeName &&
        results[0]!.device === sharing.device?.name,'CAPABILITY');
    } else if (provider === 'nvidia' && sharing.backend === 'dra') {
      const selected = (model.fixture as GpuModelFixture).gpuDevices;
      requireSafe(selected?.length && spec.resourceClaims?.length === selected.length && limits.every(value=>!value['nvidia.com/gpu'] && !value['appliance.magicstick.dev/nvidia-dra']),'CAPABILITY');
      const slices = await this.live.observer.list('resourceslices.resource.k8s.io');
      const actual:string[] = [];
      for (const reference of spec.resourceClaims) {
        requireSafe(reference.resourceClaimName && spec.containers.some(c=>c.resources?.claims?.some(r=>r.name === reference.name)),'CAPABILITY');
        const claim = await this.live.observer.get('resourceclaims.resource.k8s.io','ai',reference.resourceClaimName);
        const results = (claim.status?.allocation?.devices as {results?:Array<{driver:string;pool:string;device:string}>})?.results;
        requireSafe(results?.length === 1 && results[0]!.driver === 'gpu.nvidia.com' && results[0]!.pool === this.config.gpu!.nodeName,'CAPABILITY');
        const match=slices.flatMap(slice=>{
          const data=slice.spec as {driver?:string;nodeName?:string;devices?:Array<{name:string;attributes?:Record<string,{string?:string}>}>};
          return data.driver === 'gpu.nvidia.com' && data.nodeName === this.config.gpu!.nodeName ? data.devices ?? [] : [];
        }).find(d=>d.name === results[0]!.device);
        requireSafe(match?.attributes?.uuid?.string,'CAPABILITY'); actual.push(match.attributes.uuid.string);
      }
      requireSafe(canonical(actual.sort()) === canonical(selected.map(d=>d.uuid).sort()),'CAPABILITY');
    } else requireSafe(limits.some(value=>Number(value[`${provider}.com/gpu`]) === 1) && !spec.resourceClaims?.length,'CAPABILITY');
    const item = activation(await model.client.models(),model.client.name);
    requireSafe(item?.metadata?.uid === model.uid && item.spec?.local?.computeTarget === model.fixture.computeTarget &&
      item.spec.local.engine === model.fixture.engine,'CAPABILITY');
  }
  async lifecycle(model:GpuCreated,action:'start'|'stop'|'restart'|'edit') {
    await this.inventory(); const current = activation(await model.client.models(),model.client.name); requireSafe(current,'OWNERSHIP');
    const previous = model.generation;
    const after = action === 'edit' ? await model.client.editContext(current,Number(current.spec?.local?.contextWindow) === 1024 ? 2048 : 1024) :
      await model.client[action](current);
    await this.live.journal.modelGeneration(model.client.name,model.uid,previous,after.generation); model.generation = after.generation;
    if (action === 'stop') {
      await this.waitStopped(model);
    } else await this.ready(model);
  }
  async waitStopped(model:GpuCreated) {
    await waitModelStopped(()=>this.live.modelState(model.client,model.uid),model.client.name,
      value=>writePrivate(join(this.directory,`stop-${model.client.name}.json`),value));
    requireSafe(!(await this.inference.advertised(model.client.name)),'API');
    await this.inference.refusesStopped(model.client.name);
  }
  async remove(model:GpuCreated) {
    await this.live.cleanup(this.live.journal,{kind:'model',name:model.client.name});
    requireSafe(!(await this.inference.advertised(model.client.name)),'CLEANUP');
  }
  async slots(target:'amd-gpu'|'nvidia-gpu',used:number,total:number) {
    return poll(() => this.live.api.models(),models => {
      const slots = models.computeTargets.targets.find(item=>item.id === target)?.slots;
      return slots?.total === total && slots.used === used && slots.free === total-used;
    },{timeoutMs:120_000,intervalMs:1000,stage:'gpu-slots'});
  }
  async openModels(page:Page) {await page.goto(this.config.dashboardUrl+'/#/models',{waitUntil:'domcontentloaded'});}
  async close() {await this.live.close();}
  private async restore() {
    // Delete only recorded models before restoring backends; leave their cache
    // alone. Restoration is forbidden after any ambiguous or foreign spec write.
    for (const entry of this.live.journal.entries.filter(entry=>entry.kind === 'model' && entry.state !== 'removed'))
      await this.live.cleanup(this.live.journal,{kind:'model',name:entry.name});
    await this.inventory();
    await atStage('gpu-validation',async()=>{
      const jobs=[...await this.live.observer.list('jobs','ai'),...await this.live.observer.list('jobs',this.config.expected.applianceNamespace)];
      requireSafe(!jobs.some(unfinishedJob),'BUSY');
    });
    await atStage('recovery-sharing',()=>this.sharing.restore());
    for (const entry of this.sharing.entries) await this.waitBackend(entry.provider,entry.originalMode,entry.originalCount,
      entry.originalBackend ?? 'device-plugin',Boolean(entry.originalDefaults));
    await this.sharing.verifyRestored();
    const current = await this.live.api.models();
    for (const original of this.originalModels) {
      const item = activation(current,original.name);
      requireSafe(item?.metadata?.uid === original.uid && item.metadata.generation === original.generation &&
        canonical(item.spec) === canonical(original.spec),'CLEANUP');
    }
  }
}

export function sharingAdapter(live:LiveFoundation):SharingAdapter {
  return {
    read:async provider => {
      for (let attempt=0;attempt<5;attempt++) {
        await live.guard();
        const states = await live.api.gpuSharing(),object = await live.observer.get('moduleactivations.appliance.magicstick.dev',
          live.config.expected.applianceNamespace,provider === 'amd' ? 'amd-gpu' : 'gpu');
        const state = states.providers.find(item=>item.provider === provider);
        requireSafe(state,'CAPABILITY');
        if (state.expectedRevision === object.metadata.resourceVersion) {
          if (!state.managed) {
            const node=await live.observer.get('nodes',undefined,live.config.gpu!.nodeName);
            requireDefaultGpuBackend(state,node,live.config.gpu!.nodeUid,live.config.gpu!.bootId);
          }
          return {state,object};
        }
      }
      throw new HarnessError('CONFLICT');
    },
    apply:async (request:GpuSharingRequest) => {
      requireSafe(live.config.gpu?.acknowledgeSharingTransitions && request.nodeName === live.config.gpu.nodeName &&
        request.nodeUid === live.config.gpu.nodeUid && request.acknowledgeRestart === true &&
        request.acknowledgeSharing === (request.mode === 'shared') && request.maxModels >= 2 && request.maxModels <= 16,'MUTATION');
      const transport:typeof fetch = async (input,init={}) => {
        const url = new URL(String(input));
        requireSafe(url.origin === live.config.dashboardUrl && url.pathname === '/api/hardware/gpu-sharing' && !url.search && !url.hash &&
          init.method === 'POST' && canonical(JSON.parse(String(init.body))) === canonical(request),'MUTATION');
        await live.guard();
        const response = await live.context.request.fetch(url.href,{method:'POST',headers:{Origin:live.config.dashboardUrl,
          'Content-Type':'application/json','X-MagicStick-CSRF':'dashboard'},data:String(init.body),timeout:live.config.requestTimeoutMs,
        maxRedirects:0,failOnStatusCode:false});
        if ([400,401,403,404,409,422].includes(response.status()) &&
          (response.headers()['content-type'] ?? '').includes('application/json')) throw new SharingWriteRejected(response.status());
        requireSafe(response.status() === 202 && (response.headers()['content-type'] ?? '').includes('application/json'),'API');
        return new Response(await response.text(),{status:202,headers:{'Content-Type':'application/json'}});
      };
      const result = await new MagicStickApi({baseUrl:live.config.dashboardUrl,fetch:transport}).configureGpuSharing(request);
      requireSafe(result.accepted === true && result.mode === request.mode,'API');
    },
  };
}

/** An unset ModuleActivation alone is not proof of installation defaults: an
 * externally selected shared/MIG/DRA backend must not be silently adopted. */
export function requireDefaultGpuBackend(state:GpuSharingState,node:KubeObject,nodeUid:string,bootId?:string) {
  // Ordinary scenarios retain their boot pin. Old-run recovery has a current
  // installation/node guard but deliberately no pre-reboot acceptance pin.
  requireSafe(node.metadata.uid === nodeUid && (bootId === undefined || node.status?.nodeInfo?.bootID === bootId),'IDENTITY');
  const labels=node.metadata.labels ?? {},physical=state.provider === 'nvidia' ? Number(labels['nvidia.com/gpu.count']) : 1;
  requireSafe(!state.managed && state.available && state.mode === 'exclusive' && Number.isSafeInteger(physical) && physical > 0 &&
    Number(node.status?.allocatable?.[`${state.provider}.com/gpu`]) === physical &&
    (state.provider !== 'nvidia' || state.backend === 'time-slicing' &&
      ['', 'magicstick-exclusive'].includes(labels['nvidia.com/device-plugin.config'] ?? '') &&
      Number(labels['nvidia.com/gpu.replicas'] ?? 1) === 1 && !labels['appliance.magicstick.dev/nvidia-dra-config'] &&
      labels['nvidia.com/dra-kubelet-plugin'] !== 'true'),'CAPABILITY');
}

export function physicalDevice(devices:HardwareGpuDevice[],provider:Provider) {return devices.find(device=>device.vendor === provider)!;}
export function providerModels(models:ModelsPayload,provider:Provider) {return models.activations.filter(item=>item.spec?.enabled &&
  item.spec.local?.computeTarget === `${provider}-gpu`);}
