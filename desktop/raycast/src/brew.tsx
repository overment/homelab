import { Action, ActionPanel, Icon, List } from '@raycast/api';
import { readdir } from 'node:fs/promises';
import { useState } from 'react';
import { useSnapshot } from './shared';

// Read local Homebrew directories, without triggering auto-update or network access.
async function installed() {
  return Promise.all(['Cellar', 'Caskroom'].map(async dir => {
    const entries = await readdir(`/opt/homebrew/${dir}`, { withFileTypes: true });
    return entries.filter(e => e.isDirectory() && /^[a-z0-9][a-z0-9@+_.-]*$/i.test(e.name)).map(e => e.name).sort();
  }));
}

export default function Brew() {
  const { data, busy, reload } = useSnapshot(installed);
  const [query, setQuery] = useState('');
  return <List isLoading={busy} onSearchTextChange={setQuery} filtering searchBarPlaceholder="Installed formulae and casks…">
    <List.EmptyView title="No installed match" actions={<ActionPanel>
      {/^[a-z0-9][a-z0-9@+_.-]*$/i.test(query) && <Action.CopyToClipboard title="Copy Brew Search Command" content={`brew search ${query}`} />}
      <Action.OpenInBrowser title="Browse Homebrew" url="https://formulae.brew.sh/" />
    </ActionPanel>} />
    {data?.map((names, i) => <List.Section key={i} title={i ? 'Casks' : 'Formulae'}>
      {names.map(name => <List.Item key={name} title={name} icon={Icon.Box} actions={<ActionPanel>
        <Action.OpenInBrowser title="Open Package Details" url={`https://formulae.brew.sh/${i ? 'cask' : 'formula'}/${name}`} />
        <Action.CopyToClipboard title="Copy Package Name" content={name} />
        <Action.CopyToClipboard title="Copy Upgrade Command" content={`brew upgrade ${i ? '--cask ' : ''}${name}`} />
        {reload}
      </ActionPanel>} />)}
    </List.Section>)}
  </List>;
}
