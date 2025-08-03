import os

word_list = {
  ' -' : '-',
  'Mitteilungen' : 'Nachrichten',
  'Führung' : 'Handbuch',
  'Einführung' : 'Einleitung',
  'Versuchsgruppen' : 'Experimentiergruppen',
  'Blockeinrichtungen' : 'Einrichtungen blockieren',
  'Bediener' : 'Operator',
  'Versuchsschritte' : 'Experimentierschritte', 
}

original = '..\src\locale\messages.de.xlf'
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
