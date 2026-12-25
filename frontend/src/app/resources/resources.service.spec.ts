import { Observable } from 'rxjs';
import { DOCUMENT } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';

import { ResourcesService } from './resources.service';
import { computeBackendUrl } from '../core/api-client';

/**
 * Prompt 09 C.2 — was a "should be created" stub. Every public HTTP method is
 * pinned through `HttpTestingController`: URL (`baseUrl + path`), verb,
 * payload and — the auth mechanism this app relies on — `withCredentials`.
 *
 * Since prompt 04 cluster F the service composes the `API_CLIENT` abstraction,
 * so these specs exercise the real `HttpApiClient` against the testing
 * backend (the `API_CLIENT` token defaults to it in bare TestBeds).
 */
describe('ResourcesService (API surface — prompt 09)', () => {
  let service: ResourcesService;
  let httpMock: HttpTestingController;
  let base: string;

  /**
   * `[method, verb, path, args, body, checkBody]` — `body` is only asserted
   * for calls that actually send one (POST/PUT with arguments); GET/DELETE
   * requests must carry no body.
   */
  const CALLS: Array<[string, string, string, unknown[], unknown, boolean]> = [
    ['createSampleType', 'POST', '/create-sampletype', [{ name: 'ST' }], { name: 'ST' }, true],
    ['getSampleTypes', 'PUT', '/get-sampletypes', [true], true, true],
    ['editSampleTypes', 'PUT', '/edit-sampletypes', [[{ id: 1 }]], [{ id: 1 }], true],
    ['deleteSampleType', 'PUT', '/delete-sampletype', [{ sampletype_id: 1 }], { sampletype_id: 1 }, true],
    ['createProcessCategory', 'POST', '/create-processcategory', [{ name: 'C' }], { name: 'C' }, true],
    ['getProcessCategories', 'PUT', '/get-processcategories', [false], false, true],
    ['editProcessCategories', 'PUT', '/edit-processcategories', [[{ id: 2 }]], [{ id: 2 }], true],
    ['deleteProcessCategory', 'PUT', '/delete-processcategory', [{ category_id: 2 }], { category_id: 2 }, true],
    ['createProcessRecipe', 'POST', '/create-processrecipe', [{ name: 'R' }], { name: 'R' }, true],
    ['getProcessRecipes', 'POST', '/get-processrecipes', [{ active: true }], { active: true }, true],
    ['editProcessRecipes', 'PUT', '/edit-processrecipes', [[{ id: 3 }]], [{ id: 3 }], true],
    ['deleteProcessRecipe', 'PUT', '/delete-processrecipe', [7], 7, true],
    ['getTools', 'PUT', '/get-tools', [false], false, true],
    ['createTool', 'POST', '/create-tool', [{ name: 'T' }], { name: 'T' }, true],
    ['editTools', 'PUT', '/edit-tools', [[{ id: 4 }]], [{ id: 4 }], true],
    ['deleteTool', 'PUT', '/delete-tool', [{ tool_id: 4 }], { tool_id: 4 }, true],
    ['getOperators', 'PUT', '/get-operators', [true], true, true],
    ['createOperator', 'POST', '/create-operator', [{ name: 'O' }], { name: 'O' }, true],
    ['editOperators', 'PUT', '/edit-operators', [[{ id: 5 }]], [{ id: 5 }], true],
    ['deleteOperator', 'PUT', '/delete-operator', [{ operator_id: 5 }], { operator_id: 5 }, true],
    ['addQualification', 'POST', '/add-qualification', [{ qualification_id: 1 }], { qualification_id: 1 }, true],
    ['deleteQualification', 'POST', '/delete-qualification', [3], 3, true],
    ['getActiveResources', 'GET', '/get-active-resources', [], undefined, false],
  ];

  beforeEach(() => {
    TestBed.configureTestingModule({ imports: [HttpClientTestingModule] });
    service = TestBed.inject(ResourcesService);
    httpMock = TestBed.inject(HttpTestingController);
    base = computeBackendUrl(TestBed.inject(DOCUMENT));
  });

  afterEach(() => httpMock.verify());

  it('should be created', () => {
    expect(service).toBeTruthy();
  });

  for (const [method, verb, path, args, body, checkBody] of CALLS) {
    it(`${method}() → ${verb} ${path} with credentials`, () => {
      const callable = (service as unknown as Record<string, (...a: unknown[]) => Observable<unknown>>)[method];
      callable.call(service, ...args).subscribe();

      const req = httpMock.expectOne(`${base}${path}`);
      expect(req.request.method).toBe(verb);
      if (checkBody) {
        expect(req.request.body).toEqual(body);
      } else {
        expect(req.request.body).toBeFalsy();
      }
      // The auth mechanism (prompt 09 C.2): every request carries credentials.
      expect(req.request.withCredentials).toBeTrue();
      req.flush(null);
    });
  }

  it('categoryChange emits the selected category', () => {
    const seen: number[] = [];
    service.onCategorySelect.subscribe((id) => seen.push(id));
    service.categoryChange(5);
    expect(seen).toEqual([5]);
  });
});
