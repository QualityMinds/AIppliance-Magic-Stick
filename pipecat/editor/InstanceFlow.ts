// Compiled into the pinned, static Pipecat Flows Editor, never the dashboard.
import {useEffect, useRef, useState} from "react";
import {parse, stringify} from "yaml";
import {parseFlowYaml} from "@/lib/document/flowDocument";
import {canvasToConfig} from "@/lib/convert/canvasToConfig";
import {useFlowStore} from "@/lib/store/flowStore";
import type {FlowConfigFunction} from "@/lib/schema/flowConfig";
import type {FlowNode} from "@/lib/types/flowTypes";
import example from "./instance-example.json";
import bundles from "./flow-examples.json";

function canonical(value: unknown): string {
  return JSON.stringify(value, (_, part) =>
    part && typeof part === "object" && !Array.isArray(part)
      ? Object.fromEntries(Object.keys(part).sort().map(key => [key, part[key]])) : part);
}

export function useInstanceFlow(
  open: (text: string, name: string) => boolean,
  showStart: (value: boolean) => void,
  text: string, starting: boolean, nodes: FlowNode[], globals: FlowConfigFunction[],
) {
  const match = /^([a-z0-9-]+)\.pipecat\.(.+)$/.exec(location.host);
  const name = match?.[1];
  const dashboard = match ? "https://" + match[2] : "";
  const channel = useRef<MessagePort | null>(null);
  const [baseline, setBaseline] = useState("");
  useEffect(() => {
    if (!name || !dashboard) return;
    if (window.parent === window) {
      location.replace(dashboard + "/?pipecat-flow=" + name);
      return;
    }
    function receive(event: MessageEvent) {
      const port = event.ports[0];
      if (event.origin !== dashboard || event.source !== window.parent ||
          !port || channel.current || event.data?.type !== "pipecat:open") return;
      channel.current = port;
      try {
        const flow = parse(event.data.flow || example);
        if (!open(stringify(flow), name!)) {
          port.postMessage({type: "error"});
          return;
        }
        showStart(false);
        setBaseline(canonical(flow));
        port.onmessage = ({data}) => {
          if (data?.type === "saved") setBaseline(canonical(parse(data.flow)));
        };
      } catch {
        port.postMessage({type: "error"});
      }
    }
    window.addEventListener("message", receive);
    window.parent.postMessage("pipecat:ready", dashboard);
    return () => {
      window.removeEventListener("message", receive);
      channel.current?.close();
      channel.current = null;
    };
  }, [name, dashboard, open, showStart]);

  useEffect(() => {
    if (!baseline || !channel.current) return;
    // The upstream canvas and YAML pane sync on different debounces. Never
    // save the previous valid graph while a newer edit is incomplete.
    const parsed = parseFlowYaml(text);
    const config = canonical(parsed.config);
    const canvas = canonical(canvasToConfig(nodes, globals, useFlowStore.getState().initialNode));
    const valid = !starting && !!parsed.config && config === canvas &&
      !parsed.problems.some(problem => problem.severity === "error");
    channel.current.postMessage({type: "draft", text, valid,
      changed: starting || config !== baseline || canvas !== baseline});
  }, [text, starting, baseline, nodes, globals]);

  const reset = (id?: string) => {
    const bundle = id && Object.hasOwn(bundles, id) ? bundles[id as keyof typeof bundles] : null;
    channel.current?.postMessage({type: "program", example: id,
      handlers: bundle?.handlers ?? "", variables: JSON.stringify(bundle?.variables ?? {}, null, 2)});
  };
  useEffect(() => {
    if (starting && baseline) reset();
  }, [starting, baseline]);

  function openDocument(text: string, fileName: string, isExample = false) {
    if (!open(text, fileName)) return false;
    reset(isExample ? fileName : undefined);
    return true;
  }
  return {managed: !!match, openDocument};
}
