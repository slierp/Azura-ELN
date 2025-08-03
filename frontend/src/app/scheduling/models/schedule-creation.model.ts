export class ScheduleCreation {
  start_time: string = '08:00';
  end_time: string = '18:00';
  week_days: number = 31;
  schedule_duration: number = 14; // at least one day
  last_update: string = '1990-01-01T00:00:00';
  schedule_start_now: boolean = true;
  schedule_start: string = '1990-01-01T00:00:00';
  strict_prioritization: boolean = true;
  business_block: boolean = true;
  replace_existing: boolean = true;
}
