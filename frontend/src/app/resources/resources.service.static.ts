import { Injectable, Inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { DOCUMENT } from '@angular/common';
import { AppService } from '../app.service';
import { ResourcesServiceCore } from './resources.service.core';
import { Observable } from 'rxjs';
import { SampleType } from './models/sampletype.model';
import { Category } from './models/category.model';
import { Recipe } from './models/recipe.model';
import { Tool } from './models/tool.model';
import { Operator } from './models/operator.model';
import { Qualification } from './models/qualification.model';
import { ActiveResources } from './models/active-resources.model';

@Injectable({
  providedIn: 'root'
})
export class ResourcesService extends ResourcesServiceCore {

  sampletypes = [{"id":"45c884f8-8d1a-4c9d-85a7-c23d610454ef","name":"As-cut","active":true,"unit":"wafer","specification":"M10","previous_id":0},{"id":"7dcfaff8-0c73-4e4f-b66b-11141e6817c1","name":"Textured","active":true,"unit":"wafer","specification":"M10","previous_id":0}];
  categories = [{"id":"41dc9563-d53b-4268-b0ff-631262111219","previous_id":0,"name":"B diffusion","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"7f84dd08-9f5b-46b5-8f76-8eed249a89c2"},{"id":"604c4639-ed2d-4cb9-8a94-de43caded1aa","previous_id":0,"name":"Cleaning","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"83116733-6b86-4906-9360-e7bb37773eb6"},{"id":"7f84dd08-9f5b-46b5-8f76-8eed249a89c2","previous_id":0,"name":"Diffusion","active":true,"operator":false,"tool":false,"groups":false,"dependency":false,"time":false,"chain":false,"restrict_access":false,"runsheet_access":0,"parent_id":null},{"id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d","previous_id":0,"name":"HF etch","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"83116733-6b86-4906-9360-e7bb37773eb6"},{"id":"ad3fe1b1-142b-450a-b760-8e4e9ce47019","previous_id":0,"name":"P diffusion","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"7f84dd08-9f5b-46b5-8f76-8eed249a89c2"},{"id":"b80fe518-f858-4319-befb-74ab150c2ca5","previous_id":0,"name":"Polishing","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"83116733-6b86-4906-9360-e7bb37773eb6"},{"id":"bf1fcd55-1f86-4374-a13d-3fbc11507838","previous_id":0,"name":"Texturing","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"83116733-6b86-4906-9360-e7bb37773eb6"},{"id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654","previous_id":0,"name":"Wait | pause","active":true,"operator":false,"tool":false,"groups":false,"dependency":false,"time":false,"chain":false,"restrict_access":false,"runsheet_access":0,"parent_id":null},{"id":"83116733-6b86-4906-9360-e7bb37773eb6","previous_id":0,"name":"Wet chemical","active":true,"operator":false,"tool":false,"groups":false,"dependency":false,"time":false,"chain":false,"restrict_access":false,"runsheet_access":0,"parent_id":null}];
  wait_recipes = [{"id":10,"previous_id":0,"name":"Pause","active":true,"time_fixed":"00:00:00","time_per_batch":"00:00:00","batch_size":1,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654"},{"id":7,"previous_id":0,"name":"Wait 1h","active":true,"time_fixed":"01:00:00","time_per_batch":"00:00:00","batch_size":1,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654"},{"id":8,"previous_id":0,"name":"Wait 2h","active":true,"time_fixed":"02:00:00","time_per_batch":"00:00:00","batch_size":1,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654"},{"id":9,"previous_id":0,"name":"Wait 4h","active":true,"time_fixed":"04:00:00","time_per_batch":"00:00:00","batch_size":1,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654"}];
  boron_recipes = [{"id":11,"previous_id":0,"name":"120 Ohm","active":true,"time_fixed":"00:30:00","time_per_batch":"03:00:00","batch_size":1000,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"41dc9563-d53b-4268-b0ff-631262111219"}];
  phos_recipes = [{"id":12,"previous_id":0,"name":"120 Ohm","active":true,"time_fixed":"00:30:00","time_per_batch":"02:00:00","batch_size":1000,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"ad3fe1b1-142b-450a-b760-8e4e9ce47019"}];
  cleaning_recipes = [{"id":16,"previous_id":0,"name":"SC1 clean","active":true,"time_fixed":"01:00:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Temp\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":18,"previous_id":0,"name":"SC1+2 clean","active":true,"time_fixed":"01:00:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Temp SC1\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"Temp SC2\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":17,"previous_id":0,"name":"SC2 clean","active":true,"time_fixed":"01:00:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Temp\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"}];
  hf_recipes = [{"id":15,"previous_id":0,"name":"BSG removal","active":true,"time_fixed":"00:10:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":13,"previous_id":0,"name":"Native oxide","active":true,"time_fixed":"00:10:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":14,"previous_id":0,"name":"PSG removal","active":true,"time_fixed":"00:10:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"}];
  polish_recipes = [{"id":20,"previous_id":0,"name":"Alkaline","active":true,"time_fixed":"01:00:00","time_per_batch":"00:30:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Etch\",\"value\":10,\"unit\":\"µm\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"b80fe518-f858-4319-befb-74ab150c2ca5"}];
  tex_recipes = [{"id":19,"previous_id":0,"name":"Random pyramid","active":true,"time_fixed":"01:00:00","time_per_batch":"00:15:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Etch\",\"value\":5,\"unit\":\"µm\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"bf1fcd55-1f86-4374-a13d-3fbc11507838"}];
  tools = [{"id":"c68967d8-594e-4fba-ad2f-4b2fd025f546","start_time":"00:00","end_time":"00:00","name":"Batch clean 1","previous_id":0,"active":true,"specification":"Batch cleaning tool","availability_set":false,"week_days":127,"object_type":0,"area":"Wet lab"},{"id":"fceff463-2cd1-4f8f-bc2d-0fc09b3b115a","start_time":"00:00","end_time":"00:00","name":"Batch clean 2","previous_id":0,"active":true,"specification":"Batch cleaning tool","availability_set":false,"week_days":127,"object_type":0,"area":"Wet lab"},{"id":"b7f2f3c0-1475-4193-93dc-5da9631f90d3","start_time":"00:00","end_time":"00:00","name":"Batch texture 1","previous_id":0,"active":true,"specification":"Batch texturing tool","availability_set":false,"week_days":127,"object_type":0,"area":"Wet lab"},{"id":"7d3d8ee5-60b4-4fbb-ba0c-ae386808e372","start_time":"00:00","end_time":"00:00","name":"Batch texture 2","previous_id":0,"active":true,"specification":"Batch texturing tool","availability_set":false,"week_days":127,"object_type":0,"area":"Wet lab"},{"id":"21bdb02c-3c87-4a2a-8e28-d1def967df07","start_time":"00:00","end_time":"00:00","name":"Diffusion Boron","previous_id":0,"active":true,"specification":"Boron diffusion furnace","availability_set":false,"week_days":127,"object_type":0,"area":"Furnace lab"},{"id":"5cbb154e-3a60-4d3e-a269-b6a72170305a","start_time":"00:00","end_time":"00:00","name":"Diffusion Phos","previous_id":0,"active":true,"specification":"Phosphorus diffusion furnace","availability_set":false,"week_days":127,"object_type":0,"area":"Furnace lab"}];
  operators = [{"id":"d303b92b-5995-4d1a-933f-60114f52dd91","start_time":"08:00","end_time":"16:00","name":"Operator 1","previous_id":0,"active":true,"specification":"Operator description","availability_set":true,"week_days":127,"object_type":1,"area":""},{"id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","start_time":"12:00","end_time":"20:00","name":"Operator 2","previous_id":0,"active":true,"specification":"Operator description","availability_set":true,"week_days":127,"object_type":1,"area":""}];
  qualifications = [{"id":7,"object_type":0,"object_id":"21bdb02c-3c87-4a2a-8e28-d1def967df07","category_id":"41dc9563-d53b-4268-b0ff-631262111219"},{"id":8,"object_type":1,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","category_id":"41dc9563-d53b-4268-b0ff-631262111219"},{"id":9,"object_type":1,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","category_id":"41dc9563-d53b-4268-b0ff-631262111219"},{"id":10,"object_type":0,"object_id":"5cbb154e-3a60-4d3e-a269-b6a72170305a","category_id":"ad3fe1b1-142b-450a-b760-8e4e9ce47019"},{"id":11,"object_type":1,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","category_id":"ad3fe1b1-142b-450a-b760-8e4e9ce47019"},{"id":12,"object_type":1,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","category_id":"ad3fe1b1-142b-450a-b760-8e4e9ce47019"},{"id":13,"object_type":0,"object_id":"c68967d8-594e-4fba-ad2f-4b2fd025f546","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":14,"object_type":0,"object_id":"fceff463-2cd1-4f8f-bc2d-0fc09b3b115a","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":15,"object_type":1,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":16,"object_type":1,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":17,"object_type":0,"object_id":"c68967d8-594e-4fba-ad2f-4b2fd025f546","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":18,"object_type":0,"object_id":"fceff463-2cd1-4f8f-bc2d-0fc09b3b115a","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":19,"object_type":1,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":20,"object_type":1,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":21,"object_type":0,"object_id":"b7f2f3c0-1475-4193-93dc-5da9631f90d3","category_id":"bf1fcd55-1f86-4374-a13d-3fbc11507838"},{"id":22,"object_type":0,"object_id":"7d3d8ee5-60b4-4fbb-ba0c-ae386808e372","category_id":"bf1fcd55-1f86-4374-a13d-3fbc11507838"},{"id":23,"object_type":1,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","category_id":"bf1fcd55-1f86-4374-a13d-3fbc11507838"},{"id":24,"object_type":1,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","category_id":"bf1fcd55-1f86-4374-a13d-3fbc11507838"},{"id":25,"object_type":0,"object_id":"b7f2f3c0-1475-4193-93dc-5da9631f90d3","category_id":"b80fe518-f858-4319-befb-74ab150c2ca5"},{"id":26,"object_type":0,"object_id":"7d3d8ee5-60b4-4fbb-ba0c-ae386808e372","category_id":"b80fe518-f858-4319-befb-74ab150c2ca5"},{"id":27,"object_type":1,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","category_id":"b80fe518-f858-4319-befb-74ab150c2ca5"},{"id":28,"object_type":1,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","category_id":"b80fe518-f858-4319-befb-74ab150c2ca5"},{"id":29,"object_type":0,"object_id":"5cbb154e-3a60-4d3e-a269-b6a72170305a","category_id":"41dc9563-d53b-4268-b0ff-631262111219"}];
  resources = {"categories":[{"id":"41dc9563-d53b-4268-b0ff-631262111219","previous_id":0,"name":"B diffusion","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"7f84dd08-9f5b-46b5-8f76-8eed249a89c2"},{"id":"604c4639-ed2d-4cb9-8a94-de43caded1aa","previous_id":0,"name":"Cleaning","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"83116733-6b86-4906-9360-e7bb37773eb6"},{"id":"7f84dd08-9f5b-46b5-8f76-8eed249a89c2","previous_id":0,"name":"Diffusion","active":true,"operator":false,"tool":false,"groups":false,"dependency":false,"time":false,"chain":false,"restrict_access":false,"runsheet_access":0,"parent_id":null},{"id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d","previous_id":0,"name":"HF etch","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"83116733-6b86-4906-9360-e7bb37773eb6"},{"id":"ad3fe1b1-142b-450a-b760-8e4e9ce47019","previous_id":0,"name":"P diffusion","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"7f84dd08-9f5b-46b5-8f76-8eed249a89c2"},{"id":"b80fe518-f858-4319-befb-74ab150c2ca5","previous_id":0,"name":"Polishing","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"83116733-6b86-4906-9360-e7bb37773eb6"},{"id":"bf1fcd55-1f86-4374-a13d-3fbc11507838","previous_id":0,"name":"Texturing","active":true,"operator":true,"tool":true,"groups":true,"dependency":true,"time":true,"chain":true,"restrict_access":false,"runsheet_access":0,"parent_id":"83116733-6b86-4906-9360-e7bb37773eb6"},{"id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654","previous_id":0,"name":"Wait | pause","active":true,"operator":false,"tool":false,"groups":false,"dependency":false,"time":false,"chain":false,"restrict_access":false,"runsheet_access":0,"parent_id":null},{"id":"83116733-6b86-4906-9360-e7bb37773eb6","previous_id":0,"name":"Wet chemical","active":true,"operator":false,"tool":false,"groups":false,"dependency":false,"time":false,"chain":false,"restrict_access":false,"runsheet_access":0,"parent_id":null}],"recipes":[{"id":12,"previous_id":0,"name":"120 Ohm","active":true,"time_fixed":"00:30:00","time_per_batch":"02:00:00","batch_size":1000,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"ad3fe1b1-142b-450a-b760-8e4e9ce47019"},{"id":11,"previous_id":0,"name":"120 Ohm","active":true,"time_fixed":"00:30:00","time_per_batch":"03:00:00","batch_size":1000,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"41dc9563-d53b-4268-b0ff-631262111219"},{"id":20,"previous_id":0,"name":"Alkaline","active":true,"time_fixed":"01:00:00","time_per_batch":"00:30:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Etch\",\"value\":10,\"unit\":\"µm\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"b80fe518-f858-4319-befb-74ab150c2ca5"},{"id":15,"previous_id":0,"name":"BSG removal","active":true,"time_fixed":"00:10:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":13,"previous_id":0,"name":"Native oxide","active":true,"time_fixed":"00:10:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":14,"previous_id":0,"name":"PSG removal","active":true,"time_fixed":"00:10:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":10,"previous_id":0,"name":"Pause","active":true,"time_fixed":"00:00:00","time_per_batch":"00:00:00","batch_size":1,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654"},{"id":19,"previous_id":0,"name":"Random pyramid","active":true,"time_fixed":"01:00:00","time_per_batch":"00:15:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Etch\",\"value\":5,\"unit\":\"µm\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"bf1fcd55-1f86-4374-a13d-3fbc11507838"},{"id":16,"previous_id":0,"name":"SC1 clean","active":true,"time_fixed":"01:00:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Temp\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":18,"previous_id":0,"name":"SC1+2 clean","active":true,"time_fixed":"01:00:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Temp SC1\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"Temp SC2\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":17,"previous_id":0,"name":"SC2 clean","active":true,"time_fixed":"01:00:00","time_per_batch":"00:05:00","batch_size":100,"customization":true,"custom_settings":"[{\"parameter\":\"Temp\",\"value\":70,\"unit\":\"°C\",\"active\":true},{\"parameter\":\"HF\",\"value\":1,\"unit\":\"%\",\"active\":true},{\"parameter\":\"HCl\",\"value\":1,\"unit\":\"%\",\"active\":true}]","same_day_needed":true,"protocol":"","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":7,"previous_id":0,"name":"Wait 1h","active":true,"time_fixed":"01:00:00","time_per_batch":"00:00:00","batch_size":1,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654"},{"id":8,"previous_id":0,"name":"Wait 2h","active":true,"time_fixed":"02:00:00","time_per_batch":"00:00:00","batch_size":1,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654"},{"id":9,"previous_id":0,"name":"Wait 4h","active":true,"time_fixed":"04:00:00","time_per_batch":"00:00:00","batch_size":1,"customization":false,"custom_settings":null,"same_day_needed":true,"protocol":"","category_id":"6df73f8c-0d00-4ba1-acff-3620ff7a1654"}],"qualifications":[{"id":7,"object_type":0,"object_id":"21bdb02c-3c87-4a2a-8e28-d1def967df07","category_id":"41dc9563-d53b-4268-b0ff-631262111219"},{"id":8,"object_type":1,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","category_id":"41dc9563-d53b-4268-b0ff-631262111219"},{"id":9,"object_type":1,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","category_id":"41dc9563-d53b-4268-b0ff-631262111219"},{"id":10,"object_type":0,"object_id":"5cbb154e-3a60-4d3e-a269-b6a72170305a","category_id":"ad3fe1b1-142b-450a-b760-8e4e9ce47019"},{"id":11,"object_type":1,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","category_id":"ad3fe1b1-142b-450a-b760-8e4e9ce47019"},{"id":12,"object_type":1,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","category_id":"ad3fe1b1-142b-450a-b760-8e4e9ce47019"},{"id":13,"object_type":0,"object_id":"c68967d8-594e-4fba-ad2f-4b2fd025f546","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":14,"object_type":0,"object_id":"fceff463-2cd1-4f8f-bc2d-0fc09b3b115a","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":15,"object_type":1,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":16,"object_type":1,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","category_id":"3c6bfb73-0742-4ed7-b7b6-ca81056f314d"},{"id":17,"object_type":0,"object_id":"c68967d8-594e-4fba-ad2f-4b2fd025f546","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":18,"object_type":0,"object_id":"fceff463-2cd1-4f8f-bc2d-0fc09b3b115a","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":19,"object_type":1,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":20,"object_type":1,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","category_id":"604c4639-ed2d-4cb9-8a94-de43caded1aa"},{"id":21,"object_type":0,"object_id":"b7f2f3c0-1475-4193-93dc-5da9631f90d3","category_id":"bf1fcd55-1f86-4374-a13d-3fbc11507838"},{"id":22,"object_type":0,"object_id":"7d3d8ee5-60b4-4fbb-ba0c-ae386808e372","category_id":"bf1fcd55-1f86-4374-a13d-3fbc11507838"},{"id":23,"object_type":1,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","category_id":"bf1fcd55-1f86-4374-a13d-3fbc11507838"},{"id":24,"object_type":1,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","category_id":"bf1fcd55-1f86-4374-a13d-3fbc11507838"},{"id":25,"object_type":0,"object_id":"b7f2f3c0-1475-4193-93dc-5da9631f90d3","category_id":"b80fe518-f858-4319-befb-74ab150c2ca5"},{"id":26,"object_type":0,"object_id":"7d3d8ee5-60b4-4fbb-ba0c-ae386808e372","category_id":"b80fe518-f858-4319-befb-74ab150c2ca5"},{"id":27,"object_type":1,"object_id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","category_id":"b80fe518-f858-4319-befb-74ab150c2ca5"},{"id":28,"object_type":1,"object_id":"d303b92b-5995-4d1a-933f-60114f52dd91","category_id":"b80fe518-f858-4319-befb-74ab150c2ca5"}],"tools":[{"id":"c68967d8-594e-4fba-ad2f-4b2fd025f546","start_time":"00:00","end_time":"00:00","name":"Batch clean 1","previous_id":0,"active":true,"specification":"Batch cleaning tool","availability_set":false,"week_days":127,"object_type":0,"area":"Wet lab"},{"id":"fceff463-2cd1-4f8f-bc2d-0fc09b3b115a","start_time":"00:00","end_time":"00:00","name":"Batch clean 2","previous_id":0,"active":true,"specification":"Batch cleaning tool","availability_set":false,"week_days":127,"object_type":0,"area":"Wet lab"},{"id":"b7f2f3c0-1475-4193-93dc-5da9631f90d3","start_time":"00:00","end_time":"00:00","name":"Batch texture 1","previous_id":0,"active":true,"specification":"Batch texturing tool","availability_set":false,"week_days":127,"object_type":0,"area":"Wet lab"},{"id":"7d3d8ee5-60b4-4fbb-ba0c-ae386808e372","start_time":"00:00","end_time":"00:00","name":"Batch texture 2","previous_id":0,"active":true,"specification":"Batch texturing tool","availability_set":false,"week_days":127,"object_type":0,"area":"Wet lab"},{"id":"21bdb02c-3c87-4a2a-8e28-d1def967df07","start_time":"00:00","end_time":"00:00","name":"Diffusion Boron","previous_id":0,"active":true,"specification":"Boron diffusion furnace","availability_set":false,"week_days":127,"object_type":0,"area":"Furnace lab"},{"id":"5cbb154e-3a60-4d3e-a269-b6a72170305a","start_time":"00:00","end_time":"00:00","name":"Diffusion Phos","previous_id":0,"active":true,"specification":"Phosphorus diffusion furnace","availability_set":false,"week_days":127,"object_type":0,"area":"Furnace lab"}],"operators":[{"id":"d303b92b-5995-4d1a-933f-60114f52dd91","start_time":"08:00","end_time":"16:00","name":"Operator 1","previous_id":0,"active":true,"specification":"Operator description","availability_set":true,"week_days":127,"object_type":1,"area":""},{"id":"8dacefd5-a24c-4c39-b522-2f7e3ca6fab0","start_time":"12:00","end_time":"20:00","name":"Operator 2","previous_id":0,"active":true,"specification":"Operator description","availability_set":true,"week_days":127,"object_type":1,"area":""}]};

  constructor(
    private _appService: AppService,
    private _http: HttpClient,      
    @Inject(DOCUMENT) private __doc: Document,
  ) { super(_appService,_http,__doc); }

  staticResponse<T = Object>(response: object): Observable<T> {
    return new Observable((subscriber) => {setTimeout(()=>{subscriber.next(response as T);subscriber.complete();}, 300);});    
  }

  staticResponse200<T = Object>(): Observable<T> {
    const response = {"code": 200, "status":"success"};
    return this.staticResponse<T>(response);  
  }

  override createSampleType(formData: any): Observable<SampleType[]> {
    return this.staticResponse(this.sampletypes);
  }

  override getSampleTypes(active: boolean): Observable<SampleType[]> {
    return this.staticResponse(this.sampletypes);
  }

  override editSampleTypes(sampletypesData: any): Observable<SampleType[]> {
    return this.staticResponse(this.sampletypes);
  }

  override deleteSampleType(formData: any): Observable<SampleType[]> {
    return this.staticResponse(this.sampletypes);
  }

  override createProcessCategory(formData: any): Observable<Category[]> {
    return this.staticResponse(this.categories);
  }

  override getProcessCategories(active: boolean): Observable<Category[]> {
    return this.staticResponse(this.categories);
  }

  override editProcessCategories(formData: any): Observable<Category[]> {
    return this.staticResponse(this.categories);
  }

  override deleteProcessCategory(formData: any): Observable<Category[]> {
    return this.staticResponse(this.categories);
  }
  
  generateProcessRrcipes(category: string) {
    let response = {};
    
    switch(category) {
      case "6df73f8c-0d00-4ba1-acff-3620ff7a1654":
        response = this.wait_recipes;
        break;
      case "41dc9563-d53b-4268-b0ff-631262111219":
        response = this.boron_recipes;        
        break;
      case "ad3fe1b1-142b-450a-b760-8e4e9ce47019":
        response = this.phos_recipes;        
        break;
      case "604c4639-ed2d-4cb9-8a94-de43caded1aa":
        response = this.cleaning_recipes; 
        break;
      case "3c6bfb73-0742-4ed7-b7b6-ca81056f314d":
        response = this.hf_recipes; 
        break;   
      case "b80fe518-f858-4319-befb-74ab150c2ca5":
        response = this.polish_recipes; 
        break;   
      case "bf1fcd55-1f86-4374-a13d-3fbc11507838":
        response = this.tex_recipes; 
        break;                                 
    }

    return response;
  }

  override createProcessRecipe(formData: any): Observable<Recipe[]> {
    return this.staticResponse(this.generateProcessRrcipes(formData.selected_category));
  }

  override getProcessRecipes(formData: any): Observable<Recipe[]> {
    return this.staticResponse(this.generateProcessRrcipes(formData.category_id));
  }

  override editProcessRecipes(formData: any): Observable<Recipe[]> {
    return this.staticResponse(this.generateProcessRrcipes(formData[-1]));
  }

  override deleteProcessRecipe(index: number): Observable<void> {
    return this.staticResponse200();
  }  

  override getTools(active: boolean): Observable<Tool[]> {
    return this.staticResponse(this.tools);
  }

  override createTool(formData: any): Observable<Tool[]> {
    return this.staticResponse(this.tools);
  }

  override editTools(formData: any): Observable<Tool[]> {
    return this.staticResponse(this.tools);
  }

  override deleteTool(formData: any): Observable<Tool[]> {
    return this.staticResponse(this.tools);
  }

  override getOperators(active: boolean): Observable<Operator[]> {
    return this.staticResponse(this.operators);
  }

  override createOperator(formData: any): Observable<Operator[]> {
    return this.staticResponse(this.operators);
  }

  override editOperators(formData: any): Observable<Operator[]> {
    return this.staticResponse(this.operators);
  }

  override deleteOperator(formData: any): Observable<Operator[]> {
    return this.staticResponse(this.operators);
  }
  
  override addQualification(formData: any): Observable<Qualification[]> {
    return this.staticResponse(this.qualifications);
  }

  override deleteQualification(index: number): Observable<Qualification[]> {
    return this.staticResponse(this.qualifications);
  }  

  override getActiveResources(): Observable<ActiveResources> {
    return this.staticResponse(this.resources);
  }

}
