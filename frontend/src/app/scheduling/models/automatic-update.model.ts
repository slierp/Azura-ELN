export class AutomaticUpdate {
  update_now: boolean = true;
  update_date: string = '1990-01-01T00:00:00';
  clear_all: boolean = false;
}

export class RecurringAutomaticUpdate {
  update_time: string = '00:00';
  week_days: number = 31;
  clear_all: boolean = false;
  clear_old: number = 14;
  enable: boolean = false;
}
