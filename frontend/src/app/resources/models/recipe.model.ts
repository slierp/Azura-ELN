export class Recipe {
  id: number = 0;
  previous_id: number = 0;
  name: string = '';
  active: boolean = true;
  category_id: number = 0;
  time_fixed: string = '00:00';
  time_per_batch: string = '00:00';
  batch_size: number = 1;
  customization: boolean = false;
  custom_settings: any = JSON.stringify([]); // list in JSON for storing custom parameter objects
  same_day_needed: boolean = true;
  protocol: string = '';

  constructor(id?: number, name?: string, category_id?: number) {
    if(id) this.id = id;
    if(name) this.name = name;
    if(category_id) this.category_id = category_id;
  }
}

