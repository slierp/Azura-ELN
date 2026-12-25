import { Component, ChangeDetectionStrategy } from '@angular/core';
import { SchedulingMasterComponent } from '../scheduling-master/scheduling-master.component'
import { Item, RowElement } from '../models/gantt-chart.model';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { NgClass } from '@angular/common';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { RouterLink } from '@angular/router';
import { ViewTimelineComponent } from '../view-timeline/view-timeline.component';
import { MakeBookingTimelineComponent } from '../make-booking-timeline/make-booking-timeline.component';
import { EditScheduleTimelineComponent } from '../edit-schedule-timeline/edit-schedule-timeline.component';
import { PageShellComponent } from '../../layout/page-shell/page-shell.component';
import dayjs from 'dayjs';
import { RefreshGuardService } from '../../core/refresh-guard.service';
import { navfields } from '../scheduling.enums'
import { tooltips, extrafields } from '../scheduling-master/scheduling-master.enums'
import { apiresponses, navfields as app_navfields } from '../../app.enums';
import { describeApiError } from '../../shared/api-error';

@Component({
    selector: 'app-timeline-master',
    imports: [TooltipDirective, NgClass, FontAwesomeModule, RouterLink, ViewTimelineComponent, MakeBookingTimelineComponent, EditScheduleTimelineComponent, PageShellComponent],
    providers: [RefreshGuardService],
    templateUrl: './timeline-master.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './timeline-master.component.css'
})
export class TimelineMasterComponent extends SchedulingMasterComponent {

  override tooltips = tooltips;
  override extrafields = extrafields;
  override sort_mode: number = 1;

  // The timeline has no nav entry of its own; reuse the existing localised
  // label instead of inventing a new string (prompt 07, zero i18n drift).
  readonly timelineTitle = app_navfields.timeline;

  override getScheduleData() {
    this.subscription = this.schedulingService.getScheduleData().subscribe(
      {
        next: (res: any) => {

          if (!res) return;

          this.initializeScheduleData(res)

          // items
          let header_codes: number[] = [];
          let _items: Item[] = res.items;

          // create row from uniques header_ids
          _items.forEach((_item: Item) => {
            header_codes.push(_item.code)
          });

          const uniqueHeaderCodes = Array.from(new Set(_items.map(item => item.code)));
          uniqueHeaderCodes.forEach(headerCode => {
            const header = _items.find(item => item.code === headerCode)!;
            const element = new RowElement();
            element.prefix = header.prefix;
            element.code = header.code;
            element.owner = header.name;
            this.row_elements.push(element);
          });

          // re-number elements consecutively
          this.row_elements.forEach((element: any, index: number) => {
            element.id = index
          });

          // process django items and assign them to rows
          _items.forEach((_item: any) => {
            const newItem: Item = {
              id: _item.id,
              user_id: _item.user_id,
              header_id: _item.header_id,
              code: _item.code,
              prefix: _item.prefix,
              user_booking: _item.user_booking,
              previous_id: _item.previous_id,
              name: _item.name,
              object_id: _item.object_id,
              object_type: _item.object_type,
              start: dayjs(new Date(_item.start + 'Z').toLocaleString('en-US', { timeZone: this.timezone })),
              end: dayjs(new Date(_item.stop + 'Z').toLocaleString('en-US', { timeZone: this.timezone })),
              row_id: -1, // do not display by default
              blocked: false,
              resource_name: '',
              area: '',
            };

            const elementIndex = this.row_elements.findIndex(element => element.code === newItem.code);
            if (elementIndex !== -1) {
              newItem.row_id = elementIndex;
              [newItem.resource_name,newItem.area] = this.getResourceNames(newItem.object_type, newItem.object_id);
            }

            this.items.push(newItem);
          });

          this.createBlockingItems();
          this.schedulingService.itemsChange(this.items);
          this.schedulingService.masterRefresh();
          this.api_response = true;

        },
        error: (err) => {
          this.api_response = false;
          this.notify.fail(`${apiresponses.read_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        },
      }
    );
  }

  private getResourceNames(objectType: number, objectId: number): [string,string] {
    switch (objectType) {
      case 0:
        const tool = this.tools.find(tool => tool.object_id === objectId);       
        return [tool?.name || '', tool?.area || '']
      case 1:
        const operator = this.operators.find(operator => operator.object_id === objectId);       
        return [operator?.name || '', operator?.area || '']
      case 2:
        return [navfields.wait_s,''];
      default:
        return ['',''];
    }
  }  
}
