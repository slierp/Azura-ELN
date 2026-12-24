import { Component, OnInit, Input, OnDestroy, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder,ReactiveFormsModule, FormGroup } from '@angular/forms';
import { RunsheetsService } from '../../../runsheets.service';
import { TooltipDirective } from '../../../../ui/tooltip.directive';
import { NgClass } from '@angular/common';
import { LinkyModule } from 'ngx-linky';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { NotificationDirective } from '../../../../ui/notification.directive';
import { ChildEditStepComponent } from './child-edit-step.component';
import { Step } from '../../../models/step.model'

@Component({
    selector: 'app-step',
    imports: [TooltipDirective, ReactiveFormsModule, NgClass, LinkyModule, FontAwesomeModule, NotificationDirective],
    templateUrl: './step.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: '../steps.component.css'
})
export class StepComponent extends ChildEditStepComponent { // child class with printing/viewing functions only

  constructor(
    public __formBuilder: FormBuilder,
    public __runsheetsService: RunsheetsService,
    public __library: FaIconLibrary, 
  ) { super(__formBuilder,__runsheetsService,__library); }

  printEmpty(input: string): string {
    return input || 'None';
  }

  printTimeDelta(sign: boolean, duration: string): string {
    const [hoursStr, minsStr] = duration.split(":");
    const hours = +hoursStr;
    const mins = +minsStr;

    if (duration === '00:00:00') return '-';
    if (!hours && !mins) return '-';

    const signPrefix = sign ? '+' : '-';
    const minsPrefix = mins < 10 ? '0' : '';
    const hoursPrefix = hours < 10 ? '0' : '';

    if (hours > 99) return `${signPrefix}${hours}h`;
    if (mins) return `${signPrefix}${hoursPrefix}${hours}:${minsPrefix}${mins}`;
    return `${signPrefix}${hours}h`;
  }

  printGroupSelection(input?: [Step, any[]]): string {
    let step = null;
    let _groups = null;
    if(input) { step = input[0]; _groups = input[1]; }
    else if(this.step) { step = this.step; _groups = this.groups; }
    if(!step || !_groups) return "None";

    let result: string = "";

    switch (step.selection_method) {
      case 0: { // None
        result = "None";
        break;
      }
      case 1: { // All groups
        result = "All groups";
        break;
      }
      case 2: { // All odd groups
        result = "All odd groups";
        break;
      }
      case 3: { // All even groups
        result = "All even groups";
        break;
      }
      case 4: { // Select range
        let boolArray = this.runsheetsService.intToBoolArray(step.selected_groups).reverse();
        const firstIndex = boolArray.findIndex(x => x);
        const lastIndex = boolArray.length - boolArray.reverse().findIndex(x => x) - 1;

        if (firstIndex < 0 || firstIndex === lastIndex) return "None";
        else if (lastIndex < _groups.length) { result = _groups[firstIndex].label + "-" + _groups[lastIndex].label; }
        break;
      }
      case 5: { // Select any
        result = this.printAnySelection(step.selected_groups, _groups);
        break;
      }
    }

    return result || "None";
  }  

  printAnySelection(selected_groups: number, _groups: any[]): string { // bug if you delete a group, need to loop over groups not selected_groups

    let boolArray = this.runsheetsService.intToBoolArray(selected_groups).reverse();

    if (boolArray.length > _groups.length) { return ''; }

    let groupsList: string = '';

    for (let index = 0; index < _groups.length; index++) {
      if (!boolArray[index]) continue;

      const runsheetRange = this.countBooleanLength(index, boolArray);

      if (runsheetRange === 0) break;
      
      if (groupsList.length) groupsList += ',';

      if (runsheetRange > 2) {
        groupsList += `${_groups[index].label}-${_groups[index + runsheetRange - 1].label}`;
      } else if (runsheetRange > 1) {
        groupsList += `${_groups[index].label},${_groups[index + 1].label}`;
      } else {
        groupsList += _groups[index].label;
      }

      index += runsheetRange;
    }

    return groupsList;
  }

  countBooleanLength(index: number, array: boolean[]): number {
    let count = 0;
    for (let i = index; i < array.length && array[i]; i++) {
      count++;
    }
    return count;
  }
  
  calcSize(input?: [Step, any[]]): number {
    let step = null;
    let _groups = null;
    if(input) { step = input[0]; _groups = input[1]; }
    else if(this.step) { step = this.step; _groups = this.groups; }
    if(!step || !_groups) return 0;

    let selection_method = step.selection_method;
    let size = 0;

    // use groups information stored in step if step has been stopped
    if (step.operator_stop.length && step.stop_groups != null) { _groups = step.stop_groups }
  
    switch (selection_method) {
      case 0: { // None
        break;
      }
      case 1: { // All groups
        size = _groups.reduce((acc: any, group: any) => acc + group.size, 0);
        break;
      }
      case 2: { // All odd groups
        if(_groups.filter) size += _groups.filter((_: any, i: number) => i % 2 === 0).reduce((acc: any, group: any) => acc + group.size, 0);
        break;
      }
      case 3: { // All even groups        
        if(_groups.filter) size += _groups.filter((_: any, i: number) => i % 2 !== 0).reduce((acc: any, group: any) => acc + group.size, 0);
        break;
      }
      case 4: { // Select range
        const boolArray = this.runsheetsService.intToBoolArray(step.selected_groups).reverse();
        let first_set = false;
        let first = 0;
        let last = 0;

        boolArray.forEach((value: boolean, j: number) => { // find first and last group of range
          if (value && !first_set) {
            first = j;
            first_set = true;
          }
          else if (value) {
            last = j;
          }
        });

        if (first === last) { size = 0; }
        else if (last < _groups.length) {
          for (let k = first; k <= last; k++) {
            size += _groups[k].size;
          }
        }    

        break;
      }
      case 5: { // Select any
        const boolArray = this.runsheetsService.intToBoolArray(step.selected_groups).reverse();
        size += boolArray.reduce((acc, value, j) => acc + (value && j < _groups.length ? _groups[j].size : 0), 0);
        break;
      }
    }

    return size;
  }  

  printTimeNeeded(duration: string): string {  
    const [hoursStr, minsStr] = duration.split(":");
    const hours = +hoursStr;
    const mins = +minsStr;

    if (duration === '00:00:00') return '-';
    if (!hours && !mins) return '-';

    const minsPrefix = mins < 10 ? '0' : '';
    const hoursPrefix = hours < 10 ? '0' : '';

    if (hours > 99) return `${hours}h`;
    if (mins) return `${hoursPrefix}${hours}:${minsPrefix}${mins}`;
    return `${hours}h`;
  }
  
  calcTime(input?: [Step, any[]]): string {
    let step = null;
    let _groups = null;
    if(input) { step = input[0]; _groups = input[1]; }
    else if(this.step) { step = this.step; _groups = this.groups; }
    if(!step || !_groups) return '00:00:00';

    let hours: number = 0;
    let minutes: number = 0;
    let seconds: number = 0;

    // output actual step duration if step has been started and stopped
    if (step.operator_stop.length) {
      const stop = new Date(step.stop);
      const start = new Date(step.start);

      seconds = (stop.getTime() - start.getTime()) / 1000;
    }
    // output calculated duration if step has not been started and stopped
    else {
      const fixedDuration = this.parseTime(step.time_fixed);
      const batchDuration = this.parseTime(step.time_per_batch);
      const deltaSign = step.time_delta_sign;
      const deltaDuration = this.parseTime(step.time_delta);

      const batch_size = step.batch_size;
      const size = this.calcSize([step,_groups]);

      let noBatches: number = 0;
      if (batch_size) {
        noBatches = Math.ceil(size / batch_size);
      }

      // if group selection possible but none selected then return zero/infinite
      if (step.groups && !size) {
        return '00:00:00'
      }

      hours = (batchDuration.hours * noBatches) + fixedDuration.hours + (deltaSign ? deltaDuration.hours : -deltaDuration.hours);
      minutes = (batchDuration.minutes * noBatches) + fixedDuration.minutes + (deltaSign ? deltaDuration.minutes : -deltaDuration.minutes);
      seconds = (batchDuration.seconds * noBatches) + fixedDuration.seconds;

      if (minutes < 0) {
        hours--;
        minutes += 60;
      }

      if (hours < 0 || minutes < 0) {
        return '00:00:00'
      }
    }

    // seconds to minutes
    const addMinutes = Math.floor(seconds / 60);
    seconds -= addMinutes * 60;
    minutes += addMinutes;

    // minutes to hours
    const addHours = Math.floor(minutes / 60);
    minutes -= addHours * 60;
    hours += addHours;

    return `${hours}:${minutes < 10 ? '0' : ''}${minutes}:${seconds < 10 ? '0' : ''}${seconds}`;
  }
  
  private parseTime(duration: string): { hours: number, minutes: number, seconds: number } {
    const [hoursStr, minsStr] = duration.split(":");
    return {
      hours: +hoursStr,
      minutes: +minsStr,
      seconds: +duration.split(":")[2]
    };
  }

  printStartStop(startstop: string): string {

    // print empty if datetime same as default
    if (startstop === '1990-01-01T00:00') { return "" };

    return this.runsheetsService.convertAndShortFormatFromUTCDateTime(startstop,this.locale,this.timezone)
  }

}
