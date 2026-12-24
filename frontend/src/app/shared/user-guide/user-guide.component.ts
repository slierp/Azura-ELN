import { Component, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { Location } from '@angular/common';
import { Title } from '@angular/platform-browser';
import { navfields, headerfields, buttonfields } from '../../app.enums';
import { extrafields } from './user-guide.enums';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { RouterLink } from '@angular/router';
import { NgClass } from '@angular/common';
import { SharedService } from '../shared.service';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { PageHeaderComponent } from '../page-header/page-header.component';

@Component({
    selector: 'app-user-guide',
    imports: [FontAwesomeModule, RouterLink, NgClass, TooltipDirective, PageHeaderComponent],
    templateUrl: './user-guide.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './user-guide.component.css'
})
export class UserGuideComponent implements OnInit {
  id: string | null = '';
  chapter: number = 0;
  title_prefix: string = '';

  navfields = navfields;
  extrafields = extrafields;
  headerfields = headerfields;
  buttonfields = buttonfields;

  page_section: string = 'global';
  page_component: string = 'guide';
  page_privileges: number = 0;

  constructor(
    private route: ActivatedRoute,
    private location: Location,
    private titleService: Title,
    private sharedService: SharedService,
    public library: FaIconLibrary
  ) {
    library.addIconPacks(fas);
  }

  ngOnInit(): void {
    this.title_prefix = this.titleService.getTitle();
    this.id = this.route.snapshot.paramMap.get('id')!;
    this.toggleChapter(this.id);
  }

  toggleChapter(title: string): void {
    const chapterTitles = ['general', 'experiments', 'schedules', 'facilities', 'export'];
    const chapterIndex = chapterTitles.indexOf(title);

    if (chapterIndex !== -1) {
      this.chapter = chapterIndex;
      title = chapterTitles[chapterIndex];
    } else {
      title = 'general';
      this.chapter = 0;
    }

    this.location.replaceState(`/user-guide/${title}`);
    this.titleService.setTitle(`${this.title_prefix} - ${title}`);
  }

  getBackendURL(): string {
    return this.sharedService.getBackendURL();
  }

  getFeedURL(): string {
    return `${this.getBackendURL()}/ical-feed?password`;
  }

  copyURL(): void {
    if (navigator && navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(this.getFeedURL());
    }
  }
}