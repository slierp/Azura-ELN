export class Qualification {
  id: number = 0;
  object_type: number = 0; // tool or operator or ...
  object_id: number = 0;
  category_id: number = 0;

  constructor(id?: number, object_type?: number, object_id?: number, category_id?: number) {
    if(id) this.id = id;
    if(object_type) this.object_type = object_type;
    if(object_id) this.object_id = object_id;    
    if(category_id) this.category_id = category_id;
  }
}
