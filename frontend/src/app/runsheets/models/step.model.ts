export class Step {
  id: number = 0;
  header_id: number = 0;
  previous_id: number = 0;
  process_category: string = '';
  process_recipe: string = '';
  selection_method: number = 0;
  selected_groups: number = 0;
  tool: boolean = true; // enable tool function
  tool_needed: boolean = true;
  operator: boolean = true; // enable operator function
  operator_needed: boolean = false;
  start: string = '1990-01-01T00:00:00';
  stop: string = '1990-01-01T00:00:00';
  operator_start: string = '';
  operator_stop: string = '';
  groups: boolean = true; // enable groups function
  notes: any = JSON.stringify([]); // list in JSON for storing note objects
  time_fixed: string = '00:00';
  time_per_batch: string = '00:00';
  time: boolean = false; // enable time delta function
  time_delta: string = '00:00';
  time_delta_sign: boolean = true; // True = add / False = subtract
  batch_size: number = 0;
  customization = false; // disable customization function
  customization_needed = false;
  custom_settings: any = JSON.stringify([]); // list in JSON for storing custome recipe settings
  same_day_needed: boolean = false;
  dependency: boolean = false; // enable dependency function
  dependency_needed: boolean = false;
  chain: boolean = false; // enable chain function
  chain_needed: boolean = false;
  move_up: number = 1;
  move_down: number = 1;
  stop_groups: any = JSON.stringify([]); // list in JSON for storing groups after step has stopped
  protocol: string = '';
}

export class ConfirmStop {
  id: number = -1;
  confirm: boolean = false;
}

export class ConfirmDelete {
  id: number = -1;
  confirm: boolean = false;
}

export class ShowAddNoteInput {
  id: number = -1;
  show: boolean = false;
}

export class ShowCustomSettings {
  id: number = -1;
  show: boolean = false;
}

export class ShowEditProtocol {
  id: number = -1;
  show: boolean = false;
}
