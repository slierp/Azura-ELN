import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

/**
 * Loading placeholder for table screens (prompt 06 F): a `.az-card` with rows
 * of shimmering bars, replacing the blank page + `apiresponses.loading` text.
 * The shimmer animation is disabled under `prefers-reduced-motion` by
 * `base.css`'s global rule; wiring the component into every table screen is
 * prompt 07.
 */
@Component({
  selector: 'app-skeleton-table',
  templateUrl: './skeleton-table.component.html',
  styleUrl: './skeleton-table.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SkeletonTableComponent {
  /** Number of placeholder rows to render. */
  readonly rows = input<number>(5);

  /** Row indices for the template loop. */
  readonly rowIndices = computed<number[]>(() => Array.from({ length: this.rows() }, (_, index) => index));
}