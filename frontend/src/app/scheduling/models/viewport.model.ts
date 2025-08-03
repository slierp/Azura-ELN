//import * as dayjs_ from 'dayjs';
//const dayjs = dayjs_;

import dayjs from 'dayjs';

export class ViewPort {
  single_workday: boolean = false;
  businesshours: boolean = true;
  day_all: boolean = true;
  day_segment: boolean = true; // AM/PM

  period_type: boolean = true; // day or week
  period_length: boolean = true; // number of days/weeks

  start: any = dayjs();
  end: any = dayjs();

  currentPeriod: any;
  currentPeriodMinuteDiff: number = 0;

  areas: string[] = [];
  area: string = '';
}
