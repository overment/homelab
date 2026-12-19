import { Action, ActionPanel, Clipboard, Form, Toast, showToast } from '@raycast/api';
import { formatJSON } from './values';

export default function FormatJSON() {
  const submit = (compact: boolean) => async ({ text }: { text: string }) => {
    try {
      await Clipboard.copy(formatJSON(text, compact), { concealed: true });
      await showToast({ style: Toast.Style.Success, title: compact ? 'Copied compact JSON' : 'Copied formatted JSON' });
    } catch {
      await showToast({ style: Toast.Style.Failure, title: 'Could not format JSON', message: 'Check the input and try again.' });
    }
  };
  return <Form actions={<ActionPanel>
    <Action.SubmitForm title="Format and Copy" onSubmit={submit(false)} />
    <Action.SubmitForm title="Minify and Copy" onSubmit={submit(true)} />
  </ActionPanel>}>
    <Form.TextArea id="text" title="JSON" placeholder="Paste JSON to format locally" enableMarkdown={false} />
  </Form>;
}
