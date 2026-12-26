export class RowElement {

  // if rowelement is facility
  id: number = 0; // id of rowelement itself
  object_id: number = 0; // id of database object
  object_type: number = 0;
  name: string = '';
  title?: string;
  availability_set: boolean = false;
  start_time: string = '00:00';
  end_time: string = '00:00';
  week_days?: number = 0;
  specification: string = '';
  area: string = '';

  // if rowelement is experiment sheet
  prefix: string = '';
  code: number = 0;
  owner: string = '';
}

export class RowItem { // object that will be plotted
  row_element: RowElement = new RowElement;
  minRowHeight: number = 0;
  itemMetas: ItemMeta[] = new Array<ItemMeta>();
}

export class ItemMeta { // positional information for items
  item: Item = new Item;
  isStart: boolean = false;
  isEnd: boolean = false;
  cssTop: number = 0;
  cssLeft: number = 0;
  cssWidth: number = 0;
}

export class Item { // scheduled item
  id: number = 0;
  code: number = 0;
  header_id: number = 0;
  user_id: number = 0;
  prefix: string = '';
  name: string = '';
  previous_id: number = 0;
  start: any;
  end: any;
  row_id: number = 0;
  object_id: number = 0;
  object_type: number = 0;
  user_booking: boolean = false;
  cssClass?: string = '';
  blocked: boolean = false;
  resource_name: string = '';
  area: string = '';
}

export class Header { // list of headerdetails
  headerDetails: HeaderDetails[] = new Array<HeaderDetails>();
}

export class HeaderDetails { // names of table columns representing days and dates
  name: string = '';
  colspan: number = 0;
  // Width of this header slice in *real* elapsed minutes between calendar
  // boundaries (hour/day/month start clipped to the viewport). The header rows
  // flex their cells by this value so a 23/25-hour DST day renders narrower/
  // wider instead of duplicating or omitting a column (B13, prompts/03).
  spanMinutes: number = 0;

  constructor(name: string, colspan: number, spanMinutes: number = 0) {
    this.name = name;
    this.colspan = colspan;
    this.spanMinutes = spanMinutes;
  }
}

export class SchedulePeriod { // works with months names, not numbers, so compatible with US and GB locale
  name: string = '1 day';
  timeFramePeriod: number = 60;
  timeFrameOverall: number = 1;
  timeFrameHeaders: string[] = ['ddd DD MMM', 'HH'];

  constructor(name: string, timeFramePeriod: number, timeFrameOverall: number, timeFrameHeaders: string[]) {
    this.name = name;
    this.timeFramePeriod = timeFramePeriod;
    this.timeFrameOverall = timeFrameOverall;
    this.timeFrameHeaders = timeFrameHeaders;
  }
}
