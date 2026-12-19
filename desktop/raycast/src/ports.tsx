import { Action, ActionPanel, Icon, List, open } from '@raycast/api';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { ports } from './values';
import { useSnapshot } from './shared';

async function listeners() {
  const { stdout } = await promisify(execFile)('/usr/sbin/lsof', ['-nP', '-a', '-u', String(process.getuid!()), '-iTCP', '-sTCP:LISTEN', '-Fpcn'], { timeout: 5000 });
  return ports(stdout);
}

export default function Ports() {
  const { data, busy, reload } = useSnapshot(listeners);
  return <List isLoading={busy} searchBarPlaceholder="Your local TCP listeners · port, process, PID…">
    {data?.map(({ pid, name, address, port }) => <List.Item key={`${pid}:${address}`} icon={Icon.Network} title={String(port)} subtitle={name}
      keywords={[String(pid), address]} accessories={[{text: address}, {text: `PID ${pid}`}]}
      actions={<ActionPanel>
        <Action.CopyToClipboard title="Copy Address" content={address} />
        <Action.CopyToClipboard title="Copy Process ID" content={String(pid)} />
        <Action title="Open Activity Monitor" onAction={() => open('/System/Applications/Utilities/Activity Monitor.app')} />
        {reload}
      </ActionPanel>} />)}
  </List>;
}
