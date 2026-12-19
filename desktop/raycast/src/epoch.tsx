import { Action, ActionPanel, Icon, List } from '@raycast/api';
import { useState } from 'react';
import { timestamp } from './values';

export default function Epoch() {
  const [text, setText] = useState('');
  return <List filtering={false} onSearchTextChange={setText} searchBarPlaceholder="Epoch seconds, milliseconds or an ISO date…">
    <List.EmptyView title="Enter a timestamp or date" />
    {timestamp(text).map(([label, value]) => <List.Item key={label} title={value} subtitle={label} icon={Icon.Clock}
      actions={<ActionPanel><Action.CopyToClipboard content={value} /></ActionPanel>} />)}
  </List>;
}
