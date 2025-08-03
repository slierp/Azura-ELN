export class Tool {
  id: number = 0;
  name: string = '';
  active: boolean = true;
  specification: string = '';
  availability_set: boolean = false;
  start_time: string = '00:00';
  end_time: string = '00:00';
  week_days: number = 31;
  area: string = '';

  // for list resources only
  category_id: number[] = [];

  constructor(id?: number, name?: string, category_id?: number[]) {
    if(id) this.id = id;
    if(name) this.name = name;
    if(category_id) this.category_id = category_id;    
  }
}

export class ConfirmDelete {
  id: number = -1;
  confirm: boolean = false;
}
