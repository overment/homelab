import { Action, Icon, Toast, showToast } from '@raycast/api';
import { useEffect, useState } from 'react';

// Read fresh state on launch and on Cmd-R. Don't poll the lab in the background.
export function useSnapshot<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T>();
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(true);
  useEffect(() => {
    let current = true;
    setBusy(true);
    load().then(result => { if (current) setData(result); })
      .catch(() => { if (current) void showToast({ style: Toast.Style.Failure, title: 'Could not load local data' }); })
      .finally(() => { if (current) setBusy(false); });
    return () => { current = false; };
  }, [revision, load]);
  const refresh = () => setRevision(value => value + 1);
  const reload = <Action title="Refresh" icon={Icon.ArrowClockwise} shortcut={{ modifiers: ['cmd'], key: 'r' }} onAction={refresh} />;
  return { data, busy, refresh, reload };
}
