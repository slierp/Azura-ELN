import { Component, ChangeDetectionStrategy } from '@angular/core';
import { MakeBookingComponent } from '../make-booking/make-booking.component'
import { Item } from '../models/gantt-chart.model';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { AppDialogDirective } from '../../ui/dialog/dialog.directive';
import { NgClass } from '@angular/common';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { ReactiveFormsModule } from '@angular/forms';

import { navfields } from '../scheduling.enums'
import { DatetimeFieldComponent } from '../../ui/datetime-field/datetime-field.component';

import dayjs from 'dayjs';
import minMax from 'dayjs/plugin/minMax';
dayjs.extend(minMax);

@Component({
    selector: 'app-make-booking-timeline',
    imports: [TooltipDirective, AppDialogDirective, NgClass, ReactiveFormsModule, FontAwesomeModule, DatetimeFieldComponent],
    templateUrl: './make-booking-timeline.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrls: ['../gantt-chart/gantt-chart.component.css', '../make-booking/make-booking.component.css']
})
export class MakeBookingTimelineComponent extends MakeBookingComponent {

  resource_selection: [number, string, number][] = []; // store object_id, name and object_type

  override checkForm(input: any): {} {
    let output = { ...input};

    if (input['object_id'] === "0") {
      delete output['object_id'];
      output['object_type'] = 2;
    }

    return output;
  }

  override findRow(item: Item): Item {

    switch (item.object_type) {
      case 0: {
        this.tools.forEach((element) => { // find name of resources
          if (element.object_id == item.object_id) {
            item.resource_name = element.name;
          }
        });
      }
      break;
      case 1: {
        this.operators.forEach((element) => { // find name of resources
          if (element.object_id == item.object_id) {
            item.resource_name = element.name;
          }
        });
      }
      break;
      case 2: {
        item.resource_name = navfields.wait_s;
      }
      break;
      default: {}
    }

    this.row_elements.forEach((element, element_index) => { // find row_id
      if (element.code == item.code) {
        item.row_id = element_index;
      }
    });

    return item;

  }

  override patchForm(y: number, prev: number, next: number, start: typeof dayjs, stop: typeof dayjs) {
    let code: number = 0;

    this.rowItems.forEach((element) => {

      next += element.minRowHeight;

      if (prev < y && y < next) {
        code = element.row_element.code; // runsheet header code
        this.selected_resource_name = `${element.row_element.prefix}${element.row_element.code}`;
      }

      prev = next;
    });

    this.resource_selection = [];

    this.tools.forEach((element) => {
      this.resource_selection.push([element.object_id, element.name, 0])
    });

    this.operators.forEach((element) => {
      this.resource_selection.push([element.object_id, element.name, 1])
    });

    this.resource_selection.push([0, navfields.wait_s, 2]) // wait step  

    this.editForm?.patchValue({
      start: start,
      stop: stop,
      code: code,
      object_id: this.resource_selection[0][0],
      object_type: this.resource_selection[0][2],
      user_booking: true,
    });
  }

}
