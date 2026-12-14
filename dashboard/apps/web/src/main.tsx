import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {QueryClient, QueryClientProvider} from '@tanstack/react-query';
import {App} from './App';
import {PipecatFlowEditor} from './PipecatFlowEditor';
import './styles.css';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchInterval: 30_000,
      retry: 1,
      staleTime: 5_000,
    },
    mutations: {retry: false},
  },
});

const flowInstance = new URLSearchParams(location.search).get('pipecat-flow');
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      {flowInstance === null ? <App /> : <PipecatFlowEditor name={flowInstance} />}
    </QueryClientProvider>
  </StrictMode>,
);
