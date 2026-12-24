import { Component, OnInit, OnDestroy, ChangeDetectionStrategy } from '@angular/core';
import { Subscription } from 'rxjs';
import { environment } from '../../app.environment';
import { ResourcesService } from '../resources.service';
import { privileges } from '../resources.enums'
import { extrafields } from './processes.enums'
import { CategoriesComponent } from './categories/categories.component';
import { RecipesComponent } from './recipes/recipes.component';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { PageHeaderComponent } from '../../shared/page-header/page-header.component';

@Component({
    selector: 'app-processes',
    imports: [CategoriesComponent, RecipesComponent, FontAwesomeModule, PageHeaderComponent],
    templateUrl: './processes.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './processes.component.css'
})
export class ProcessesComponent implements OnInit, OnDestroy {
  toggle: boolean = true;

  locale: string = 'en-GB';
  timezone: string = 'Europe/Amsterdam';
  type: string = '';

  disabled: boolean = false;

  categorySubscription: Subscription = new Subscription();

  privileges = privileges;
  extrafields = extrafields;

  page_section: string = 'resources';
  page_component: string = 'categories';  
  page_privileges: number = 1;

  constructor(
    private resourcesService: ResourcesService,
    public library: FaIconLibrary,  
  ) { library.addIconPacks(fas); }

  ngOnInit(): void {
    this.getGlobals();

    // Subscribe to category selection changes
    this.categorySubscription = this.resourcesService.onCategorySelect.subscribe(() => {
      this.toggle = false;
    });
  }

  ngOnDestroy(): void {
    // Unsubscribe from the subscription on component destroy
    this.categorySubscription?.unsubscribe();
  }

  getGlobals(): void {
    [this.locale, this.timezone, this.type] = this.resourcesService.getGlobals();

    if (this.type !== environment.COOKIE_VALUE_STAFF && this.type !== environment.COOKIE_VALUE_ADMIN) {
      this.disabled = true;
    }
  }

  onFinish(): void {
    this.toggle = true;
  }
}

