import { TestBed } from '@angular/core/testing';
import { ClipboardService } from './clipboard.service';

describe('ClipboardService', () => {
  let service: ClipboardService;

  beforeEach(() => {
    TestBed.configureTestingModule({});
    service = TestBed.inject(ClipboardService);
  });

  it('should be created', () => {
    expect(service).toBeTruthy();
  });

  it('should copy text via the Clipboard API when available', () => {
    const writeText = spyOn(navigator.clipboard, 'writeText').and.resolveTo(undefined);
    expect(service.copy_text('secret')).toBeTrue();
    expect(writeText).toHaveBeenCalledWith('secret');
  });

  it('should open links in a new tab', () => {
    const open = spyOn(window, 'open');
    service.go_to_link('https://example.com');
    expect(open).toHaveBeenCalledWith('https://example.com', '_blank');
  });
});