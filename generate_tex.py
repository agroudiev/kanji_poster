# -*- coding: utf-8
import abc
import argparse
import collections
import csv
import json
import math
import re

import colour
import jaconv
import palettable


class KanjiInfo(object):
  def __init__(self, meaning, onyomi, kunyomi, wanikani_level=None,
               grade=None):
    self.meaning = meaning
    self.onyomi = onyomi
    self.kunyomi = kunyomi
    self.wanikani_level = wanikani_level
    self.grade = grade
    self.frequency = None
    self.jlpt_level = None
    self.indices = {}


def read_wanikanji():
  kanji_info = {}

  def get_readings(reading):
    if not reading or reading in ['None', 'N/A']:
      return []
    return reading.split(',')

  with open('data/wanikani.csv') as f:
    lines = f.read()
  for line in lines.strip().split('\n'):
    level, kanji, meaning, onyomi, kunyomi = line.split(';')
    kanji_info[kanji] = KanjiInfo(meaning,
                                  get_readings(onyomi),
                                  get_readings(kunyomi),
                                  wanikani_level=int(level))

  return kanji_info


def strip_link(wiki_text):
  a, b = re.findall(r'style="font-size:2em"\|\[\[wikt:(\w+)\|(\w+)\]\]',
                    wiki_text)[0]
  if a != b:
    raise ValueError("mismatch in: %s" % wiki_text)
  return a


# Some kanji are outside the basic character set, instead these replacement
# characters are used in practice (see
# https://en.wikipedia.org/wiki/List_of_jōyō_kanji#List_of_characters for
# details).
_KANJI_REPLACEMENTS = {
    '𠮟': '叱',
    '塡': '填',
    '剝': '剥',
    '頰': '頬',
}


def merge_with_joyo(kanji_info):
  # Dumped from https://en.wikipedia.org/wiki/List_of_jōyō_kanji.
  with open('data/joyo_kanji.txt') as f:
    wiki_joyo = f.read()
  for line in wiki_joyo.strip().split('\n')[8:]:
    _, _, kanji, _, _, num_strokes, grade, _, meaning, readings = line.split(
        '||')
    kanji = strip_link(kanji)
    kanji = _KANJI_REPLACEMENTS.get(kanji, kanji)
    grade = 7 if grade == 'S' else int(grade)

    if kanji in kanji_info:
      kanji_info[kanji].grade = grade
    else:
      # Readings are of the form: "ロウ、もてあそ-ぶ<br>rō, moteaso-bu"
      readings = readings.split('<br>')[0].split('、')  # Get japanese version.
      onyomi = [r for r in readings if r == jaconv.hira2kata(r)]
      kunyomi = [r for r in readings if r == jaconv.kata2hira(r)]

      kanji_info[kanji] = KanjiInfo(meaning, onyomi, kunyomi, grade=grade)


def add_frequency(kanji_info):
  # Computed by counting the frequency of all kanji in a combination of several
  # sources:
  #  - Japanese Harry Potter from https://uk.shop.pottermore.com/collections/ebook/products/harry_potter_the_complete_collection_17_9781781106532
  #  - Stories from https://satorireader.com/
  #  - Articles from NHK Easy News: https://www3.nhk.or.jp/news/easy/
  with open('data/kanji_frequency.json') as f:
    kanji_frequency = json.load(f)
  unseen_kanji = []
  for kanji, info in kanji_info.items():
    if kanji in kanji_frequency:
      info.frequency = kanji_frequency[kanji]
    else:
      # Some Kanji never occur in any of the sources from above.
      info.frequency = 0
      unseen_kanji.append(kanji)


_SORT_INDICES = {
    'heisig': 'Heisig RTK Index',
    'rtk2': 'RTK2 Index',
    '2k1K0': '2k1KO Index',
    'opt_vocab_sort': 'Opt Vocab Sort Index',
    'kanji_leaner_course': 'Kanji Learner Course Index',
    'frequency': 'Freq.',
    'stroke_count': 'stroke count',
}


def add_sort_orders(kanji_info):
  # From https://docs.google.com/spreadsheets/d/19zorQpMJi00-b6abuvE5uBAIsMMqWVrbeHD-bIrkggQ/
  with open('data/kanken_heisig.csv') as f:
    reader = csv.DictReader(f)
    kanji_to_row = {row['Kanji']: row for row in reader}

  for kanji, info in kanji_info.items():
    if kanji in kanji_to_row:
      row = kanji_to_row[kanji]
      for label, column in _SORT_INDICES.items():
        if row[column]:
          info.indices[label] = int(row[column])


def add_radicals(kanji_info):
  # Load radical data.
  with open('data/radicals.txt') as f:
    lines = [l for l in f.read().strip().split('\n') if not l.startswith('#')]
  kanji_to_radicals = {}
  for line in lines:
    kanji, radicals = line.split(' : ')
    kanji_to_radicals[kanji] = radicals.split()

  unseen_kanji = []
  for kanji, info in kanji_info.items():
    if kanji in kanji_to_radicals:
      info.radicals = kanji_to_radicals[kanji]
    else:
      info.radicals = []
      unseen_kanji.append(kanji)


def add_jlpt_level(kanji_info):
  # Data from https://www.nihongo-pro.com/kanji-pal/list/jlpt
  with open('data/jlpt.json') as f:
    jlpt = json.load(f)
  for level, kanji_list in jlpt.items():
    level = int(level)
    for kanji in kanji_list:
      if kanji in kanji_info:
        kanji_info[kanji].jlpt_level = level


# Some of the meanings are too long to fit in one line, so we replace them with
# a shorter version.
_MEANING_REPLACEMENTS = {
    '醒': 'disillusioned',
    '餅': 'mochi',
    '麓': 'foothills',
    '壱': '1 (legal)',
    '弐': 'II, second',
    '翁': 'old man',
    '緻': 'fine',
    '箇': 'counters',
    '楷': 'printed style',
    '番': 'number (series)',
    '第': 'No.',
    '様': 'Mr., Mrs.',
    '億': '100 million',
    '署': 'govt. office',
    '枚': 'counter: sheets',
    '墾': 'break ground',
}


class Colorizer(abc.ABC):
  """Interface for different ways of coloring kanji."""
  @abc.abstractmethod
  def choose_color(self, kanji, info):
    pass


def color_maps():
  modules = [
      palettable.cartocolors.diverging,
      palettable.cartocolors.sequential,
      palettable.cmocean.diverging,
      palettable.cmocean.sequential,
      palettable.colorbrewer.diverging,
      palettable.colorbrewer.sequential,
      palettable.lightbartlein.diverging,
      palettable.lightbartlein.sequential,
      palettable.matplotlib,
      palettable.mycarta,
      palettable.scientific.diverging,
      palettable.scientific.sequential,
  ]
  cur_steps = collections.defaultdict(int)
  available_color_maps = {}
  for module in modules:
    count_start = len(available_color_maps)
    for name, obj in module.__dict__.items():
      if hasattr(obj, 'colors') and hasattr(obj, 'mpl_colors'):
        args = name.split('_')
        num_steps = int(args[1])
        name = '_'.join(args[:1] + args[2:])
        if num_steps > cur_steps[name]:
          available_color_maps[name] = obj
  return available_color_maps


_COLOR_MAPS = color_maps()


class FrequencyColorizer(Colorizer):
  """Colors kanji by the log of their frequency."""
  def __init__(self, kanji_info, colormap, max_luminance):
    self._max_luminance = max_luminance
    raw_colors = _COLOR_MAPS[colormap].hex_colors
    self._colors = [self._darken_color(c) for c in raw_colors]
    self._n_steps = len(self._colors)
    freqs = [self._log_freq(i) for i in kanji_info.values()]
    self._min, self._max = min(freqs), max(freqs)

  def _log_freq(self, info):
    min_freq = -6
    if info.frequency > 0:
      return max(min_freq, math.log10(info.frequency))
    return min_freq

  def choose_color(self, kanji, info):
    # Map the frequency to a log scale before indexing the color gradient.
    return self.color_fraction(
        (self._log_freq(info) - self._min) / (self._max - self._min))

  def color_fraction(self, fraction):
    index = int(fraction * (self._n_steps - 1))
    return self._colors[index].replace('#', '')

  def _darken_color(self, hex_color):
    # Ensure all Kanji are dark enough to easily read them on white background.
    c = colour.Color(hex_color)
    c.set_luminance(min(c.get_luminance(), self._max_luminance))
    return c.hex_l


_COLORING_METHODS = {
    'frequency': FrequencyColorizer,
}


def format_readings(readings, convert, max_chars=6):
  candidates = []
  for reading in readings:
    reading = reading.strip().replace('-', '.')
    if sum(len(c) + 1 for c in candidates) + len(reading) > max_chars:
      break
    candidates.append(reading)
  return '・'.join(convert(c) for c in candidates)


def color(text, c):
  return r'\textcolor[HTML]{%s}{%s}' % (c, text)


def tikz_node(kind, x, y, bold, text=''):
  return "\\node[%s] at (%f, %f) {%s%s%s};" % (kind, x, y, "\\textbf{" if bold else "", text, "}" if bold else "")


def get_meaning(kanji, info):
  if kanji in _MEANING_REPLACEMENTS:
    return _MEANING_REPLACEMENTS[kanji]
  else:
    return info.meaning.split(',')[0]


def render_kanji(kanji, info, x, y, colorizer, minimal, bold, kanji_lists=None):
  """Renders a kanji and related information at the specified xy position."""
  nodes = []

  known_kanji, typed_kanji, wishlist_kanji = kanji_lists

  def add_node(kind, dx, dy, text='', bold=False):
    """Adds a tikz node with the specified offset from the center."""
    nodes.append(tikz_node(kind, x + dx, y + dy, bold, text))

  if known_kanji is not None and kanji in known_kanji:
    add_node('Square, fill=yellow', 0, 0)
  elif typed_kanji is not None and kanji in typed_kanji:
    add_node('Square, fill=Salmon', 0, 0)
  elif wishlist_kanji is not None and kanji in wishlist_kanji:
    add_node('Square, fill=Apricot', 0, 0)
  elif not minimal:
    add_node('Square', 0, 0)

  if not minimal:
    if info.onyomi:
      onyomi = format_readings(info.onyomi, jaconv.hira2kata)
      add_node('Onyomi', 0.05, 0.1, '\\hbox{\\tate %s}' % onyomi)

    if info.kunyomi:
      kunyomi = format_readings(info.kunyomi, jaconv.kata2hira)
      add_node('Kunyomi', -0.05, 0.1, '\\hbox{\\tate %s}' % kunyomi)

    add_node('Meaning', 0, 1.75, get_meaning(kanji, info))

  add_node('Kanji', 0, 0.5, color(kanji, colorizer.choose_color(kanji, info)), bold)

  return nodes


def generate_poster_tex(kanji_info, colorizer, minimal=False, bold=False, kanji_lists=(None, None, None), jlpt_lines=False):
  """Generates Tex to render all kanji in kanji_info in a big poster."""
  # The center of the poster is at (0, 0). Since we are using an A0 landscape
  # poster, the total width is 118.9 and the height 84.1, so the top left corner
  # is at roughly x=59.4 and y=42.
  # TODO: We could derive cell sizes and column/row count automatically based on
  # the number of Kanji we want to show.
  cell_size = 2.05  # Must match \Size in main.tex.
  num_cols = 56

  known_kanji, typed_kanji, wishlist_kanji = kanji_lists
  found_kanji = set()

  def x(col):
    return cell_size * col - 56

  def y(row):
    return 40 - cell_size * row

  nodes = []
  line_nodes = []
  cum_freq = 0
  if jlpt_lines:
    current_jlpt_level = -1
  if jlpt_lines and known_kanji is not None:
    known_kanji_stats = [0] * 6
    jlpt_total = [0] * 6
  for i, (kanji, info) in enumerate(kanji_info):
    cum_freq += info.frequency

    row = int(i / num_cols)
    col = i % num_cols

    if jlpt_lines and info.jlpt_level != current_jlpt_level:
      current_jlpt_level = info.jlpt_level

      if col == 0:
        line_nodes.append(r"\draw[line width=1mm] (-57.5, " + str(y(row)+cell_size/2) + ") -- (57.8, " + str(y(row)) + r"+1) node[left, pos=0]  {\textbf{\Huge N" + str(0 if current_jlpt_level is None else current_jlpt_level) + "}};")
      else:
        x_sep = str(x(col - 0.5))
        line_nodes.append(r"\draw[line width=1mm, line join=round] (-57.5, " + str(y(row+1) + cell_size/2) + ") -- (" + x_sep + ", " + str(y(row+1) + cell_size/2) + r") -- (" + x_sep + ", " + str(y(row) + cell_size/2) + r") -- (57.8, " + str(y(row) + cell_size/2) + r");")
        line_nodes.append(r"\node[left] at (-57.5, " + str(y(row+1) + cell_size/2) + r") {\textbf{\Huge N" + str(0 if current_jlpt_level is None else current_jlpt_level) + "}};")

    if jlpt_lines and known_kanji is not None:
      if kanji in known_kanji:
        known_kanji_stats[0 if current_jlpt_level is None else current_jlpt_level] += 1
      found_kanji.add(kanji)
      jlpt_total[0 if current_jlpt_level is None else current_jlpt_level] += 1

    nodes.extend(render_kanji(kanji, info, x(col), y(row), colorizer, minimal, bold, kanji_lists))

    if (i + 1) % num_cols == 0 or (i + 1) == len(kanji_info):
      # If this is the last character in the row, record the cumulative
      # frequency reached.
      nodes.append(
          tikz_node('Meaning', x(-1),
                    y(row) + 0.6, '%.2f\\%%' % (cum_freq * 100)))

  # Indicate the numbers of the kanji in each row.
  for row in range(int(math.ceil(len(kanji_info) / num_cols))):
    nodes.append(
        tikz_node('Meaning', x(-1),
                  y(row) + 1.2,
                  '%d - %d' % (row * num_cols + 1, (row + 1) * num_cols)))
    
  # print the number of kanji in each JLPT level.
  if jlpt_lines and known_kanji is not None:
    for i in reversed(list(range(6))):
      print(f"  JLPT {i}: {known_kanji_stats[i]:4} / {jlpt_total[i]:4} ({int(100 * known_kanji_stats[i] / jlpt_total[i]):3}%)")
    print(f"  Total:  {sum(known_kanji_stats):4} / {sum(jlpt_total):4} ({int(100 * sum(known_kanji_stats) / sum(jlpt_total)):3}%)")

    remaining_known = known_kanji - found_kanji
    remaining_wishlist = wishlist_kanji - found_kanji
    remaining_typed = typed_kanji - found_kanji
    if remaining_known:
      print("Known kanji not found in JLPT levels:", ''.join(sorted(remaining_known)))
    if remaining_typed:
      print("Typed kanji not found in JLPT levels:", ''.join(sorted(remaining_typed)))
    if remaining_wishlist:
      print("Wishlist kanji not found in JLPT levels:", ''.join(sorted(remaining_wishlist)))

  return '\n'.join(nodes + line_nodes)


def generate_poster_html(kanji_info, colorizer):
  template = """
  <!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Kanji Poster</title>
  <script type="text/javascript" src="http://livejs.com/live.js"></script>
  <style>
  body {
    display: flex;
    flex-wrap: wrap;
  }

  .item {
    border: 1px solid lightgrey;
    height: 2.85em;
    width: 2.85em;
    position: relative;
  }

  .meaning {
    text-align: center;
  }

  .kanji {
    font-size: 1.9em;
    position: absolute;
    top: 50%%;
    left: 50%%;
    text-align: center;
    transform: translate(-50%%, -50%%);
  }

  .onyomi {
    writing-mode: vertical-rl;
    position: absolute;
    top: 1.1em;
    left: 0%%;
  }

  .kunyomi {
    writing-mode: vertical-rl;
    position: absolute;
    top: 1.1em;
    right: 0%%;
  }

  .light-text {
    font-size: 0.35em;
    color: grey;  
  }
  </style>
</head>

<body>
%s
</body>

</html>
"""
  items = []
  for kanji, info in kanji_info:
    color = '#' + colorizer.choose_color(kanji, info)
    onyomi = format_readings(info.onyomi,
                             jaconv.hira2kata) if info.onyomi else ''
    kunyomi = format_readings(info.kunyomi,
                              jaconv.kata2hira) if info.kunyomi else ''
    items.append(f"""
      <div class='item'>
        <div class='meaning light-text'>{get_meaning(kanji, info)}</div>
        <div class='onyomi light-text'>{onyomi}</div>
        <div class='kanji' style='color: {color}'>{kanji}</div>
        <div class='kunyomi light-text'>{kunyomi}</div>
      </div>
      """)

  return template % ('\n'.join(items))


def make_sort_function(index):
  def get_key(info):
    if index == 'wanikani':
      key = info.wanikani_level or 61
    if index == 'jlpt':
      key = 5 - (info.jlpt_level or 0)
    else:
      key = info.indices.get(index, 100000)
    return (key, 1 - info.frequency)

  return get_key


def main():
  parser = argparse.ArgumentParser(
      description="Generate kanji poster LaTeX source")
  parser.add_argument('--sort_by',
                      choices=['wanikani', 'jlpt'] +
                      list(_SORT_INDICES.keys()),
                      default='heisig',
                      help='How to sort Kanji on the poster, default=heisig')
  parser.add_argument(
      '--color_by',
      choices=list(_COLORING_METHODS.keys()),
      default='frequency',
      help='How to color Kanji on the poster, default=frequency')
  parser.add_argument('--colormap',
                      default='Balance',
                      help='The name of the colorcet colormap, see '
                      'https://colorcet.pyviz.org/user_guide/index.html')
  parser.add_argument('--max_luminance',
                      default=0.7,
                      type=float,
                      help='Maximum luminance for Kanji color')
  parser.add_argument('--minimal', default='minimal', action='store_true', help='Do not show readings or meanings')
  parser.set_defaults(minimal=False)
  parser.add_argument('--bold', default='bold', action='store_true', help='Display Kanji in bold')
  parser.set_defaults(bold=False)
  parser.add_argument('--known', default='known', action='store_true', help='Highlight Kanji added to known_kanji.txt')
  parser.set_defaults(known=False)
  parser.add_argument('--learning', default='learning', action='store_true', help='Highlight Kanji added to typed_kanji.txt and wishlist_kanji.txt')
  parser.set_defaults(learning=False)
  parser.add_argument('--jlpt_lines', default='jlpt_lines', action='store_true', help='Add lines to separate JLPT levels')
  parser.set_defaults(jlpt_lines=False)

  args = parser.parse_args()

  if args.jlpt_lines and not args.sort_by == 'jlpt':
    print("Warning: --jlpt_lines only works when sorting by JLPT level.")
    raise ValueError("Cannot use --jlpt_lines without --sort_by jlpt")

  kanji_info = read_wanikanji()
  merge_with_joyo(kanji_info)
  add_frequency(kanji_info)
  add_jlpt_level(kanji_info)

  # We don't use radical data at the moment, but it could be useful to
  # sort/group Kanji.
  add_radicals(kanji_info)

  add_sort_orders(kanji_info)

  colorizer = _COLORING_METHODS[args.color_by](kanji_info, args.colormap,
                                               args.max_luminance)

  if not args.minimal:
    with open('tex/footer.tex', 'w') as f:
      f.write('%d kanji covering %.2f\\%% of common Japanese text.' %
              (len(kanji_info), 100 * sum(info.frequency
                                          for info in kanji_info.values())))
      f.write(r' Data from \url{https://www.wanikani.com} and '
              r'\url{https://en.wikipedia.org/wiki/List_of_joyo_kanji}.')
      f.write(' Kanji colors using colormap %s, most to least frequent: ' %
              (args.colormap))
      steps = 15
      for i in range(steps + 1):
        f.write(color('█', colorizer.color_fraction((steps - i) / steps)))
  # else:
  if True:
    with open('tex/footer.tex', 'w') as f:
      f.write('')

  known_kanji, typed_kanji, wishlist_kanji = None, None, None
  if args.known:
    known_kanji = set()
    with open('data/known_kanji.txt') as f:
      for line in f:
        kanji = line.strip()
        if kanji in known_kanji:
          print("Warning: duplicate known kanji found:", kanji)
        known_kanji.add(kanji)

    if args.learning:
      # compute the total frequency of known kanji
      total_freq = sum(info.frequency for kanji, info in kanji_info.items() if kanji in known_kanji and info.frequency > 0)
      print("Total frequency of known kanji: %.2f%%/%.2f%%" % 
            ((total_freq * 100), 100 * sum(info.frequency for info in kanji_info.values() if info.frequency > 0)))

  if args.learning:
    typed_kanji = set()
    with open('data/typed_kanji.txt') as f:
      for line in f:
        kanji = line.strip()
        if kanji in typed_kanji:
          print("Warning: duplicate typed kanji found:", kanji)
        if kanji in known_kanji:
          print("Warning: typed kanji found in known kanji:", kanji)
        typed_kanji.add(kanji)

    wishlist_kanji = set()
    with open('data/wishlist_kanji.txt') as f:
      for line in f:
        kanji = line.strip()
        if kanji == '':
          continue
        if kanji in wishlist_kanji:
          print("Warning: duplicate wishlist kanji found in wishlist:", kanji)
        if kanji in known_kanji:
          print("Warning: known kanji found in wishlist:", kanji)
        if kanji in typed_kanji:
          print("Warning: typed kanji found in wishlist:", kanji)
        wishlist_kanji.add(kanji)

  sort_fn = make_sort_function(args.sort_by)
  kanji_info = sorted(kanji_info.items(), key=lambda kv: sort_fn(kv[1]))

  for kanji in known_kanji or typed_kanji or wishlist_kanji:
    if kanji not in dict(kanji_info):
      print("Warning: %s kanji not found in poster data" % kanji)

  with open('tex/kanji_grid.tex', 'w') as f:
    f.write(generate_poster_tex(kanji_info, colorizer, minimal=args.minimal, bold=args.bold, kanji_lists=(known_kanji, typed_kanji, wishlist_kanji), jlpt_lines=args.jlpt_lines))

  with open('html/index.html', 'w') as f:
    f.write(generate_poster_html(kanji_info, colorizer))


if __name__ == '__main__':
  main()