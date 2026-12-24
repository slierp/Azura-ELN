import { inject, Component, OnInit, OnDestroy, ChangeDetectionStrategy } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { Subscription } from 'rxjs';
import { ResourcesService } from '../resources.service';
import { privileges } from '../resources.enums'
import { extrafields } from './processes.enums'
import { CategoriesComponent } from './categories/categories.component';
import { RecipesComponent } from './recipes/recipes.component';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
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

  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }

  disabled: boolean = false;

  categorySubscription: Subscription = new Subscription();

  privileges = privileges;
  extrafields = extrafields;

  page_section: string = 'resources';
  page_component: string = 'categories';  
  page_privileges: number = 1;

  constructor(
    private resourcesService: ResourcesService,
  ) {
  }

  ngOnInit(): void {
    this.session.refresh();
    if (!this.session.canEdit()) { this.disabled = true; }

    // Subscribe to category selection changes
    this.categorySubscription = this.resourcesService.onCategorySelect.subscribe(() => {
      this.toggle = false;
    });
  }

  ngOnDestroy(): void {
    // Unsubscribe from the subscription on component destroy
    this.categorySubscription?.unsubscribe();
  }

  onFinish(): void {
    this.toggle = true;
  }
}

