import { Component, ChangeDetectionStrategy } from '@angular/core';
import { ViewScheduleComponent } from '../view-schedule/view-schedule.component'
import { TooltipDirective } from '../../ui/tooltip.directive';
import { AppDialogDirective } from '../../ui/dialog/dialog.directive';
import { NgClass } from '@angular/common';
import { RouterLink } from '@angular/router';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';

@Component({
    selector: 'app-view-timeline',
    imports: [TooltipDirective, AppDialogDirective, NgClass, RouterLink, FontAwesomeModule],
    templateUrl: './view-timeline.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrls: ['../gantt-chart/gantt-chart.component.css', '../view-schedule/view-schedule.component.css']
})
export class ViewTimelineComponent extends ViewScheduleComponent {

}
