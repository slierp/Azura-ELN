export class Category {
  id: number = 0;
  previous_id: number = 0;
  name: string = '';
  active: boolean = true;
  parent_id: number = 0; // default is zero, also applies to null in backend database
  operator: boolean = true;
  tool: boolean = true;
  groups: boolean = true;
  dependency: boolean = true;
  time: boolean = true;
  chain: boolean = true;
  restrict_access: boolean = false;
  runsheet_access: number = 0;

  constructor(id?: number, name?: string, parent_id?: number) {
    if(id) this.id = id;
    if(name) this.name = name;
    if(parent_id) this.parent_id = parent_id;
  }
}

export class ConfirmDelete {
  id: number = -1;
  confirm: boolean = false;
}
