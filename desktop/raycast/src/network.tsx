import { Action, ActionPanel, Icon, List } from '@raycast/api';
import { hostname, networkInterfaces } from 'node:os';
import { getServers } from 'node:dns';
import { useSnapshot } from './shared';

async function addresses() {
  const rows = [{ name: 'Hostname', value: hostname() }];
  for (const [name, records] of Object.entries(networkInterfaces())) {
    for (const record of records ?? []) {
      if (!record.internal) rows.push({ name: `${name} · ${record.family}`, value: record.address });
    }
  }
  return rows.concat(getServers().map(value => ({ name: 'DNS', value })));
}

export default function Network() {
  const { data, busy, reload } = useSnapshot(addresses);
  return <List isLoading={busy} searchBarPlaceholder="Hostname, interface addresses and DNS…">
    {data?.map(({ name, value }) => <List.Item key={name + value} title={value} subtitle={name} keywords={[name]} icon={Icon.Network}
      actions={<ActionPanel><Action.CopyToClipboard content={value} />{reload}</ActionPanel>} />)}
  </List>;
}
