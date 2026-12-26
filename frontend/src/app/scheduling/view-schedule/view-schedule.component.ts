import { ChangeDetectorRef, Component, OnInit, OnDestroy, ChangeDetectionStrategy } from '@angular/core';
import { SchedulingService } from '../scheduling.service';
import { GanttChartComponent } from '../gantt-chart/gantt-chart.component'
import { Item, RowItem } from '../models/gantt-chart.model';
import { ViewPort } from '../models/viewport.model';
import { Subscription } from 'rxjs';
import { navfields, apiresponses, buttonfields } from '../scheduling.enums'
import { tooltips, extrafields } from './view-schedule.enums'
import { TooltipDirective } from '../../ui/tooltip.directive';
import { AppDialogDirective } from '../../ui/dialog/dialog.directive';
import { NgClass } from '@angular/common';
import { RouterLink } from '@angular/router';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';

@Component({
    selector: 'app-view-schedule',
    imports: [TooltipDirective, AppDialogDirective, NgClass, RouterLink, FontAwesomeModule],
    templateUrl: './view-schedule.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrls: ['../gantt-chart/gantt-chart.component.css', './view-schedule.component.css']
})
export class ViewScheduleComponent extends GanttChartComponent implements OnInit, OnDestroy {

  name: string = 'ViewSchedule';

  resource_selected: boolean = false;
  selected_rowitem: RowItem = new RowItem();
  sorted_rowitem: RowItem = new RowItem();

  modal_active: boolean = false;

  master_subscription: Subscription = new Subscription();
  items_subscription: Subscription = new Subscription();
  viewport_subscription: Subscription = new Subscription();
  row_left_style_subscription: Subscription = new Subscription();

  extrafields = extrafields;
  navfields = navfields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;
  tooltips = tooltips;

  constructor(
    public override changeDetector: ChangeDetectorRef,
    schedulingService: SchedulingService,
  ) {
    super(changeDetector,schedulingService);
  }

  ngOnInit(): void {
    this.master_subscription = this.schedulingService.onMasterRefresh.subscribe(() => {
      this.process_input_master();
    });

    this.items_subscription = this.schedulingService.onItemsChange.subscribe((items: Item[]) => {
      this.items = items;
    });

    // receive changes to row left style
    this.row_left_style_subscription = this.schedulingService.onRowLeftStyleChange.subscribe((RowLeftStyle: string) => {
      this.RowLeftStyle = RowLeftStyle;
    });

    // receive changes to viewport
    this.viewport_subscription = this.schedulingService.onViewPortChange.subscribe((viewport: ViewPort) => {
      if (!this.viewport_update_self) {
        this.viewport = viewport;
        this.viewport_update_sibling = true;
        this.refresh();
      }
      else { this.viewport_update_self = false; }      
    });
  }

  override ngOnDestroy(): void {
    super.ngOnDestroy();
    [this.master_subscription, this.items_subscription, this.row_left_style_subscription, this.viewport_subscription]
    .forEach(subscription => subscription?.unsubscribe());
  }

  showResource(rowitem: RowItem): void {
    if (rowitem === this.selected_rowitem) {
      this.resetResourceSelection();
      return;
    }

    if (!rowitem.itemMetas.length) return;

    const _sorted_rowitem = { ...rowitem }; // clone item but doesn't actually clone it
    _sorted_rowitem.itemMetas.sort((a, b) => b.item.start.isBefore(a.item.start));

    this.selected_rowitem = rowitem;
    this.sorted_rowitem = _sorted_rowitem;
    this.resource_selected = true;
  }

  resetResourceSelection(): void {
    this.resource_selected = false;
    this.selected_rowitem = new RowItem();
  }

  modal_mode_on(): void {
    this.modal_active = true;
  }

  modal_mode_off(): void {
    this.modal_active = false;
  }

}

