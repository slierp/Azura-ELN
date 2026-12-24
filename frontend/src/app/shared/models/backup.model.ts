// Prompt 04, cluster G: backup response shapes for the shared service
// (`get-*-backup-status` / `create-*-backup` endpoints, consumed by the
// backups page).
export class BackupState {
  last_update: string = '';
}

export class BackupStatus {
  internal: BackupState = new BackupState();
  external: BackupState = new BackupState();
}