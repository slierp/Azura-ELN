export class Header {
  id: number = 0;
  code: number = 0;
  user_id: number = 0;
  name: string = '';
  prefix: string = '';
  title: string = '';
  budget_code: string = '';
  description: string = '';
  // defining dates as Date unfortunately does not work with html input
  created: string = '1990-01-01T00:00:00';
  last_update: string = '1990-01-01T00:00:00';
  earliest_date: string = '1990-01-01T00:00:00';
  completion_date: string = '1990-01-01T00:00:00';
  activation_date: string = '1990-01-01T00:00:00';
  priority: number = 0;
  state: number = 0;
  involved: string = '';
  filenames: any = JSON.stringify([]); // list in JSON for storing file links
}

export class CreateHeader {
  title: string = '';
  prefix: string = '';
  code_copy: number = 0;
  copy_notes: boolean = false;
}
