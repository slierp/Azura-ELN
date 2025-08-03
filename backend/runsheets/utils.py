import django

from runsheets.models import Header, Group, Step
from shared.models import Globals
from scheduling.data import globe_areas, timezones
from datetime import datetime, timedelta
try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo

import pandas as pd
import json

class UtilizationWorker(object):

    def process_utilization_data(self,form_data):

        self.obtain_timezone()

        # calculate last day of month
        month_date = datetime(form_data['year'], form_data['month'], 15)
        next_month = month_date.replace(day=28) + timedelta(days=4)
        last_date = next_month - timedelta(days=next_month.day)

        # start and end date
        start = datetime(form_data['year'], form_data['month'], 1, 0, 0, 0, 0,ZoneInfo(self.timezone_frontend))
        stop = datetime(form_data['year'], form_data['month'], last_date.day, 23, 59, 59, 0,ZoneInfo(self.timezone_frontend))

        # get steps that were started and stopped
        query = Step.objects.exclude(operator_start__exact='').exclude(operator_stop__exact='').\
            filter(start__gte=start).filter(stop__lte=stop).order_by('start').\
            values('header_id','process_category','process_recipe','start','stop','tool','groups',
                   'tool_needed','operator','operator_needed','stop_groups')

        steps_query = pd.DataFrame(list(query))

        if not len(steps_query):
            return

        # get associated headers and groups
        unique_headers = steps_query['header_id'].unique()

        query = Header.objects.filter(id__in=unique_headers).values('id','code','prefix','name','title','budget_code')
        headers_query = pd.DataFrame(list(query))
        headers_query = headers_query.rename(columns={'name': 'name'})

        all_steps = pd.DataFrame()

        # process one runsheet at a time, just like autoscheduler
        for unique_header in unique_headers:
            steps_match = steps_query['header_id'] == unique_header
            steps = steps_query[steps_match].copy()

            steps['tool_needed'] = steps['tool'] & steps['tool_needed']
            steps['operator_needed'] = steps['operator'] & steps['operator_needed']
            steps['duration'] = steps['stop'] - steps['start']
            steps = steps.drop(columns=['tool','operator','start','stop'])

            headers_match = headers_query['id'] == unique_header
            header = headers_query[headers_match].squeeze().to_dict() # without to_dict 'name' is converted to int for some godawful reason

            steps['prefix'] = header['prefix']
            steps['code'] = header['code']
            steps['title'] = header['title']
            steps['name'] = header['name']
            steps['budget_code'] = header['budget_code']

            # get amount of samples from group information stored in steps
            steps['amount'] = 0

            try:
                for index in range(len(steps)):
                    stop_groups = steps['stop_groups'].iat[index]
                
                    if stop_groups:
                        groups = pd.read_json(stop_groups) 

                        if len(groups):
                            steps['amount'].iat[index] = groups['size'].sum()
            except:
                pass

            all_steps = pd.concat([all_steps,steps],ignore_index=True)

        all_steps['runsheet'] = all_steps['prefix'] + all_steps['code'].map(str)
        move_column = all_steps.pop('runsheet')
        all_steps.insert(0, 'runsheet', move_column)
        all_steps = all_steps.drop(columns=['prefix','code','header_id','stop_groups','groups'])
        all_steps = all_steps.rename(columns={'name': 'Owner', 'process_category': 'Category', 'process_recipe': 'Recipe',\
            'tool_needed': 'Equipment utilization', 'operator_needed': 'Operator utilization', 'duration': 'Duration',\
            'title': 'Title', 'budget_code': 'Budget code', 'amount': 'Sample amount','runsheet': 'Experiment sheet'})
        
        if not form_data['include_all']:

            drop_columns = []

            if not form_data['category']:
                drop_columns.append('Category')

            if not form_data['recipe']:
                drop_columns.append('Recipe')

            if not form_data['code']:
                drop_columns.append('Budget code')

            if not form_data['author']:
                drop_columns.append('Owner')

            if not form_data['title']:
                drop_columns.append('Title')

            if not form_data['amount']:
                drop_columns.append('Sample amount')

            if not form_data['duration']:
                drop_columns.append('Duration')

            if not form_data['tool']:
                drop_columns.append('Equipment utilization')

            if not form_data['operator']:
                drop_columns.append('Operator utilization')
            
            all_steps = all_steps.drop(columns=drop_columns)

        return all_steps.to_csv(index=False)

    def obtain_timezone(self):

        # retrieve frontend timezone
        try:
            global_settings = Globals.objects.get(pk=1)
        except:
            self.timezone_frontend = 'Europe/Amsterdam'
            return

        globe_area = globe_areas[global_settings.globe_area]
        area_timezones = []

        for timezone in timezones:
            split = timezone.split('/')

            if split[0] == globe_area:
                area_timezones.append(split[1])

        area_timezones = sorted(area_timezones)
        zone = area_timezones[global_settings.timezone];
        self.timezone_frontend = globe_area + '/' + zone

class GroupsWorker(object):

    def process_groups_data(self,step_instance):

        json_object = []
        groups = Group.objects.filter(header_id=step_instance.header_id).order_by('id')
                
        flags_list = [False]*len(groups)
        method = step_instance.selection_method

        if method <= 3:
            for i in range(len(groups)):

                if method == 1 or (method == 2 and i%2 == 0) or (method == 3 and i%2 == 1):
                    flags_list[i] = True
                    continue

        if method > 3:
            binary_list = bin(step_instance.selected_groups)
            reverse_list = binary_list[-1:1:-1] # 0b part cut out as well

            for j,value in enumerate(reverse_list):
                if value == '1':
                    flags_list[j] = True

            if method == 4: # select range
                first_set = False
                first = 0
                last = 0

                # find first and last group of range
                for j,value in enumerate(flags_list):

                    if value and not first_set:
                        first = j
                        first_set = True
                    elif value:
                        last = j

                if first == last:
                    flags_list = [False]*len(groups)
                elif last < len(groups):
                    for j in range(first,last):
                        flags_list[j] = True

        for i in range(len(groups)):
            if flags_list[i]:
                json_object.append({'label': groups[i].label, 'description': groups[i].description, 'sample_type': groups[i].sample_type, 'size': groups[i].size})
        
        return json.dumps(json_object)