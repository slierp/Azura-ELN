import os

word_list = {
  ' -' : '-',
  ' planning ' : ' tijdschema ',
  'Planningsperiode' : 'Tijdschemaperiode',
  'schema' : 'tijdschema',
  'tijdtijdschema' : 'tijdschema',
  'tijdtijdtijdschema' : 'tijdschema',
  'Tijdtijdschema' : 'Tijdschema',
  'Tijdtijdtijdschema' : 'Tijdschema',
  'Blokfaciliteiten' : 'Blokkeren',
  'Alles of alles' : 'Enkele of alles',
  '<target>Elk</target>' : '<target>Enkele</target>',
  ' duur ' : ' tijdsduur ',
  'Duur' : 'Tijdsduur',
  'pilootlijn' : 'pilotlijn',
  'Invoering' : 'Introductie',
  'Gids' : 'Handleiding',
  'experimentlading' : 'experimentblad',
  'Experimentlading' : 'Experimentblad',
  'Step toevoegen' : 'Stap toevoegen',
  'EXPERIMENT BLAD' : 'Experimentblad',
  'Administrateur Access Rights' : 'Administrateurtoegangsrechten',
  'Stap Time Duration' : 'Tijdsduur stap',
  'gede-geactiveerd' : 'gedeactiveerd',
  'experimentlada' : 'experimentbladen',
  'exploitanten' : 'operatoren',
  'naar de root' : 'naar de wortel',
  'rootcategorie' : 'hoofdcategorie',
  'root van de boom' : 'wortel van de boom',
  'rootcategorieën' : 'hoofdcategorieën',
  'experimentladderen' : 'experimentblad',  
}

original = '..\src\locale\messages.nl.xlf'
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
