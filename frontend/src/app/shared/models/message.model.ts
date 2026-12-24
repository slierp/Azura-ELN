export class Message {
  // Send payload fields (send-message body).
  to_user: string = '';
  to_all: boolean = false;
  message: string = '';
  // Prompt 04, cluster G: the shell polls get-messages and flags unread ones
  // (app.component.core.ts) — the field was accessed but never declared.
  new_message: boolean = false;
  // Received-message fields (get-messages rows; same shape as the local
  // interface in messages.component.ts, which this model now satisfies).
  id: number = 0;
  from_user: string = '';
  date: string = '';
}
