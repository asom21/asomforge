// 在配置中心与运行工作区之间切换并同步页面参数。
import { useEffect, useState } from 'react';
import { Workspace } from '../features/workflows/Workspace';
import { ConfigurationPage } from './ConfigurationPage';

export function App() {
  const [mode, setMode] = useState<'workspace' | 'configuration'>(() =>
    new URLSearchParams(window.location.search).get('view') === 'configuration'
      ? 'configuration'
      : 'workspace',
  );

  useEffect(() => {
    const url = new URL(window.location.href);
    if (mode === 'configuration') url.searchParams.set('view', 'configuration');
    else url.searchParams.delete('view');
    window.history.replaceState(null, '', url);
  }, [mode]);

  if (mode === 'workspace') {
    return <Workspace onOpenConfiguration={() => setMode('configuration')} />;
  }
  return <ConfigurationPage onOpenWorkspace={() => setMode('workspace')} />;
}
