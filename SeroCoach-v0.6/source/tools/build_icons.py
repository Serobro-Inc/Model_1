# Builds sim/web/visual_icons.js: a name -> emoji index covering the everyday Unicode emoji set (objects, food, animals,
# body, places, transport, tools, weather, activities...), so the coach can show ANY everyday object by name.
# Source: the `emoji` package metadata (BSD-licensed names + aliases, Unicode CLDR short names). Run with -I.
import json, re, sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
SRC = r'C:\Temp\sero_scratch\emoji_dl\x\emoji\unicode_codes\emoji.json'
OUT = r'C:\Temp\serocoach\sim\web\visual_icons.js'
d = json.load(open(SRC, encoding='utf-8'))
SKIN = re.compile('[\U0001F3FB-\U0001F3FF]')
SKIP_NAME = re.compile(r'flag|keycap|skin_tone|regional_indicator|_light_|_dark_|_medium|^(man|woman|person|men|women|people)_(and|with|in|holding)|'
                       r'_(man|woman)$|^(man|woman)_|^family|couple|kiss|^(red|orange|yellow|green|blue|purple|brown|black|white)_(square|circle|heart)$|'
                       r'^(large|small|medium)_|^input_|^(a|b|ab|o)_button|_button$|^japanese|^(cl|cool|free|id|new|ng|ok|sos|up|vs)_button|'
                       r'^(top|soon|on|end|back)_arrow|^(clock|hour|thirty|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)_?o', re.I)
STOP = {'with', 'and', 'of', 'the', 'a', 'face', 'button', 'symbol', 'sign', 'mark'}
index, seen = {}, set()


def words(name):
    return [w for w in re.split(r'[_\s\-:]+', name.lower()) if w]


def add(key, ch, prio):
    key = re.sub(r'[^a-z0-9 ]', '', key.lower().replace('_', ' ')).strip()
    if not key or len(key) < 2:
        return
    cur = index.get(key)
    if cur is None or prio < cur[1]:
        index[key] = (ch, prio)


for ch, v in d.items():
    if v.get('status') != 2 or SKIN.search(ch) or '\u200d' in ch and len(ch) > 3:       # fully qualified, no skin tones, short ZWJ only
        continue
    name = v.get('en', '').strip(':')
    if not name or SKIP_NAME.search(name):
        continue
    seen.add(ch)
    add(name, ch, 0)                                       # full CLDR name: "hot beverage", "light bulb"
    for a in v.get('alias') or []:
        add(a.strip(':'), ch, 1)                           # GitHub/Slack aliases: "coffee", "bulb"
    ws = [w for w in words(name) if w not in STOP]
    if len(ws) >= 2:
        add(ws[-1], ch, 3)                                 # head noun: "bulb", "beverage"
    elif len(ws) == 1:
        add(ws[0], ch, 2)

# everyday words the CLDR names miss (left = what people say, right = an existing index key)
EXTRA = {
    'water': 'droplet', 'glass of water': 'glass of milk', 'tea': 'teacup without handle', 'coffee': 'hot beverage', 'phone': 'mobile phone',
    'smartphone': 'mobile phone', 'computer': 'laptop', 'pc': 'desktop computer', 'tv': 'television', 'car': 'automobile', 'money': 'money bag',
    'cash': 'dollar banknote', 'bank': 'bank', 'house': 'house', 'home': 'house with garden', 'doctor': 'hospital', 'medicine': 'pill',
    'medication': 'pill', 'vaccine': 'syringe', 'injection': 'syringe', 'brain': 'brain', 'heart': 'anatomical heart', 'lungs': 'lungs',
    'bone': 'bone', 'tooth': 'tooth', 'eye': 'eye', 'ear': 'ear', 'nose': 'nose', 'hand': 'raised hand', 'muscle': 'flexed biceps',
    'exercise': 'person lifting weights', 'run': 'person running', 'walk': 'person walking', 'sleep': 'bed', 'bed': 'bed', 'alarm': 'alarm clock',
    'time': 'stopwatch', 'clock': 'mantelpiece clock', 'calendar': 'calendar', 'idea': 'light bulb', 'light': 'light bulb', 'battery': 'battery',
    'electricity': 'high voltage', 'power': 'electric plug', 'plug': 'electric plug', 'fire': 'fire', 'heat': 'fire', 'cold': 'snowflake',
    'ice': 'ice', 'rain': 'cloud with rain', 'sun': 'sun', 'weather': 'sun behind cloud', 'wind': 'wind face', 'earth': 'globe showing europe africa',
    'world': 'globe with meridians', 'internet': 'globe with meridians', 'email': 'email', 'letter': 'envelope', 'message': 'speech balloon',
    'book': 'open book', 'school': 'school', 'study': 'books', 'pen': 'pen', 'pencil': 'pencil', 'paper': 'page facing up', 'document': 'page facing up',
    'chart': 'chart increasing', 'growth': 'chart increasing', 'decline': 'chart decreasing', 'graph': 'bar chart', 'money growth': 'chart increasing',
    'key': 'key', 'lock': 'locked', 'password': 'locked with key', 'shop': 'convenience store', 'store': 'department store', 'cart': 'shopping cart',
    'gift': 'wrapped gift', 'food': 'fork and knife with plate', 'meal': 'fork and knife with plate', 'bread': 'bread', 'egg': 'egg', 'milk': 'glass of milk',
    'salt': 'salt', 'sugar': 'candy', 'fruit': 'red apple', 'vegetable': 'carrot', 'kettle': 'teapot', 'pan': 'cooking', 'pot': 'pot of food',
    'fridge': 'ice', 'oven': 'fire', 'tap': 'potable water', 'shower': 'shower', 'bath': 'bathtub', 'toilet': 'toilet', 'soap': 'soap',
    'baby': 'baby', 'child': 'child', 'kid': 'child', 'person': 'person standing', 'people': 'busts in silhouette', 'team': 'busts in silhouette',
    'friend': 'people hugging', 'family': 'house with garden', 'dog': 'dog face', 'cat': 'cat face', 'plant': 'potted plant', 'tree': 'deciduous tree',
    'flower': 'tulip', 'seed': 'seedling', 'bike': 'bicycle', 'bus': 'bus', 'train': 'train', 'plane': 'airplane', 'ship': 'ship', 'road': 'motorway',
    'traffic light': 'vertical traffic light', 'map': 'world map', 'location': 'round pushpin', 'goal': 'direct hit', 'target': 'direct hit',
    'win': 'trophy', 'prize': 'trophy', 'medal': 'sports medal', 'music': 'musical note', 'game': 'video game', 'ball': 'soccer ball',
    'warning': 'warning', 'danger': 'warning', 'stop': 'stop sign', 'ok': 'check mark', 'yes': 'check mark', 'no': 'cross mark',
    'question': 'red question mark', 'tools': 'hammer and wrench', 'repair': 'wrench', 'settings': 'gear', 'machine': 'gear', 'factory': 'factory',
    'robot': 'robot', 'ai': 'robot', 'magnet': 'magnet', 'test tube': 'test tube', 'science': 'microscope', 'virus': 'microbe', 'germ': 'microbe',
    'bacteria': 'microbe', 'dna': 'dna', 'atom': 'atom symbol', 'rocket': 'rocket', 'stress': 'face with steam from nose', 'happy': 'grinning face',
    'sad': 'crying face', 'angry': 'pouting face', 'tired': 'sleepy face', 'calm': 'relieved face', 'worry': 'worried face', 'anxious': 'anxious face with sweat',
    'think': 'thinking face', 'sick': 'face with thermometer', 'fever': 'thermometer', 'temperature': 'thermometer', 'scale': 'balance scale',
    'justice': 'balance scale', 'weight': 'balance scale', 'ruler': 'straight ruler', 'measure': 'straight ruler', 'calculator': 'abacus',
    'savings': 'money bag', 'piggy bank': 'money bag', 'credit card': 'credit card', 'wallet': 'purse', 'receipt': 'receipt',
    # everyday concepts that have no picture of their own -> the closest familiar one
    'solar panel': 'sun', 'solar': 'sun', 'mortgage': 'house', 'rent': 'house', 'loan': 'bank', 'debt': 'money with wings', 'interest': 'chart increasing',
    'interest rate': 'chart increasing', 'compound interest': 'chart increasing', 'tax': 'receipt', 'salary': 'money bag', 'income': 'money bag',
    'budget': 'abacus', 'price': 'label', 'discount': 'label', 'invest': 'chart increasing', 'stock': 'chart increasing', 'router': 'satellite antenna',
    'wifi': 'satellite antenna', 'signal': 'antenna bars', 'network': 'globe with meridians', 'data': 'floppy disk', 'file': 'file folder',
    'folder': 'file folder', 'app': 'mobile phone', 'website': 'globe with meridians', 'search': 'magnifying glass tilted left', 'photo': 'framed picture',
    'video': 'movie camera', 'server': 'desktop computer', 'code': 'laptop', 'blood': 'drop of blood', 'cell': 'microbe', 'gut': 'pretzel',
    'stomach': 'pretzel', 'kidney': 'beans', 'pain': 'adhesive bandage', 'wound': 'adhesive bandage', 'injury': 'adhesive bandage', 'diet': 'green salad',
    'protein': 'cut of meat', 'fat': 'cheese wedge', 'carbs': 'bread', 'vitamin': 'pill', 'caffeine': 'hot beverage', 'alcohol': 'wine glass',
    'smoking': 'cigarette', 'hydration': 'droplet', 'thirst': 'droplet', 'hunger': 'fork and knife with plate', 'mood': 'performing arts',
    'emotion': 'performing arts', 'fear': 'fearful face', 'panic': 'face screaming in fear', 'relax': 'relieved face', 'meditation': 'lotus',
    'yoga': 'lotus', 'focus': 'magnifying glass tilted left', 'habit': 'spiral calendar', 'routine': 'spiral calendar',
    'deadline': 'hourglass done', 'wait': 'hourglass done', 'delay': 'hourglass done', 'speed': 'high voltage', 'gravity': 'red apple', 'force': 'flexed biceps',
    'friction': 'fire', 'pressure': 'balloon', 'gas': 'balloon', 'air': 'wind face', 'oxygen': 'wind face', 'carbon dioxide': 'dashing away',
    'pollution': 'factory', 'recycling': 'recycling symbol', 'waste': 'wastebasket', 'trash': 'wastebasket', 'energy': 'high voltage', 'engine': 'gear',
    'fuel': 'fuel pump', 'petrol': 'fuel pump', 'charging': 'battery', 'job': 'briefcase', 'work': 'briefcase', 'office': 'office building',
    'meeting': 'busts in silhouette', 'boss': 'person standing', 'customer': 'person standing', 'contract': 'page with curl', 'law': 'balance scale',
    'police': 'police car light', 'government': 'classical building', 'vote': 'ballot box with ballot', 'news': 'newspaper',
    'weekend': 'beach with umbrella', 'holiday': 'beach with umbrella', 'travel': 'airplane', 'goal': 'bullseye', 'target': 'bullseye',
    'ok': 'check mark', 'yes': 'check mark',
    # parts of machines and the home that models like to name
    'pipe': 'plunger', 'tube': 'test tube', 'pump': 'gear', 'compressor': 'gear', 'motor': 'gear', 'radiator': 'fire', 'heater': 'fire',
    'coil': 'fire', 'boiler': 'fire', 'fan': 'wind face', 'air conditioner': 'snowflake', 'cooler': 'snowflake', 'filter': 'funnel',
    'valve': 'wrench', 'switch': 'electric plug', 'wire': 'electric plug', 'cable': 'electric plug', 'socket': 'electric plug', 'sensor': 'satellite antenna',
    'chip': 'desktop computer', 'processor': 'desktop computer', 'memory': 'floppy disk', 'screen': 'desktop computer', 'monitor': 'desktop computer',
    'speaker': 'speaker high volume', 'microphone': 'studio microphone', 'headphones': 'headphone', 'remote': 'mobile phone', 'antenna': 'satellite antenna',
    'satellite': 'satellite', 'pipe water': 'potable water', 'drain': 'potable water', 'sink': 'potable water', 'window': 'window', 'wall': 'brick',
    'roof': 'house', 'garden': 'potted plant', 'soil': 'potted plant', 'root': 'seedling', 'leaf': 'leaf fluttering in wind', 'sunlight': 'sun',
    'immune system': 'shield', 'antibody': 'shield', 'white blood cell': 'shield', 'nerve': 'high voltage', 'neuron': 'brain', 'spine': 'bone',
    'joint': 'bone', 'eye drop': 'droplet', 'sweat': 'droplet', 'tear': 'droplet', 'sugar level': 'candy', 'insulin': 'syringe', 'calorie': 'fire',
    'piston': 'gear', 'cylinder': 'gear', 'crankshaft': 'gear', 'exhaust': 'dashing away', 'brake': 'stop sign', 'tyre': 'wheel', 'tire': 'wheel',
    'steering wheel': 'wheel', 'gearbox': 'gear', 'watering can': 'droplet', 'hose': 'droplet', 'seed': 'seedling', 'fertiliser': 'seedling',
    'chlorophyll': 'leaf fluttering in wind', 'glucose': 'candy', 'starch': 'potato', 'ice cube': 'ice', 'steam': 'cloud', 'vapour': 'cloud',
    'vapor': 'cloud', 'molecule': 'atom symbol', 'electron': 'atom symbol', 'current': 'high voltage', 'voltage': 'high voltage', 'magnet field': 'magnet',
    'thermostat': 'thermometer', 'insulation': 'brick', 'window glass': 'window', 'light switch': 'light bulb', 'fuse': 'high voltage',
}
for k, target in EXTRA.items():
    t = re.sub(r'[^a-z0-9 ]', '', target.lower())
    if t in index:
        add(k, index[t][0], -1)
miss = [k for k, t in EXTRA.items() if re.sub(r'[^a-z0-9 ]', '', t.lower()) not in index]
out = {k: v[0] for k, v in sorted(index.items())}
js = ('// GENERATED by tools/build_icons.py from the `emoji` package metadata (BSD) - Unicode CLDR names + aliases -> emoji.\n'
      '// Used by visual.js to show any everyday object by name. %d names, %d distinct pictures.\n'
      'export const ICONS = %s;\n') % (len(out), len(set(out.values())), json.dumps(out, ensure_ascii=False, separators=(',', ':')))
open(OUT, 'w', encoding='utf-8').write(js)
print('names', len(out), 'pictures', len(set(out.values())), 'kb', len(js.encode()) // 1024, 'missing extras', miss)
for w in ['coffee', 'kettle', 'heart', 'lungs', 'brain', 'pill', 'car', 'battery', 'bulb', 'piggy bank', 'tooth', 'microbe', 'umbrella', 'washing machine', 'toaster', 'stethoscope', 'bicycle', 'traffic light']:
    print(w, out.get(w, '-'))
