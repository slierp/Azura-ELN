import os

word_list = {
  ' -' : '-',
  'DATE ACTUEL' : 'Période actuelle',
  'expérience' : 'expérimentation',
  'Expérience' : 'Expérimentation',
  '<target>Pas</target>' : '<target>Étapes</target>',
  '<target>Pas de pas</target>' : '<target>Pas d\'étapes</target>',
  '<target>Dépendance à pas</target>' : '<target>Dépendance à l\'égard des étapes</target>',
  '<target>Chaînage de pas</target>' : '<target>Enchaînement d\'étapes</target>',
  '<target>Durée de pas</target>' : '<target>Durée de l\'étape</target>',
  '<target>Numéro de pas</target>' : '<target>Numéro d\'étape</target>',
}

original = '..\src\locale\messages.fr.xlf'
tmp = 'tmp.xlf'

# copy original
with open(original, 'r') as original_copy, open(tmp, 'w') as output_file:
    input_data = original_copy.read()
    output_file.write(input_data)

# replace strings and write to original file
with open(tmp) as input_file, open(original, 'w') as output_file:
    input_data = input_file.read()
    for key, value in word_list.items():
        input_data = input_data.replace(key, value)

    output_file.write(input_data)

os.remove(tmp)
