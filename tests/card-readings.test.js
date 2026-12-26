/**
 * Shows readings on the real card scripts and styles in Chrome.
 */

const assert = require('assert')
const { readFileSync } = require('fs')
const { join } = require('path')
const { chromePath, evaluate, withChromePage } = require('./headless-chrome')

const cardFile = (language, name) =>
  readFileSync(join(__dirname, '..', 'src', 'languages', language, 'card', name), 'utf8')

const showField = async (client, language, text, settings) => {
  const attributes = Object.entries(settings).map(([name, value]) => `data-${name}="${value}"`).join(' ')
  const { frameTree } = await client.send('Page.getFrameTree')
  await client.send('Page.setDocumentContent', {
    frameId: frameTree.frame.id,
    html: `<!doctype html><html><head><meta charset="utf-8">
      <style>${cardFile(language, 'styles.css')}${cardFile(language, 'support.css')}</style></head>
      <body class="card"><script>window.pycmd = () => {}</script>
      <div class="migaku-card migaku-card-back"><div class="migaku-card-sentence" style="width: 400px">
      <div class="field" ${attributes}>${text}</div></div></div>${cardFile(language, 'support.html')}</body></html>`,
  })
}

/**
 * The field as a reader sees it, with each reading in round brackets after the text it stands over.
 */
const shownText = (client) => evaluate(client, `(() => {
  const field = document.querySelector('.field').cloneNode(true)
  field.querySelectorAll('.popup').forEach((popup) => popup.remove())
  field.querySelectorAll('ruby').forEach((ruby) => {
    let under = ''
    for (const node of [...ruby.childNodes]) {
      if (node.nodeName !== 'RT') under = node.textContent
      else node.replaceWith(node.textContent ? '(' + (under || 'NOTHING') + ': ' + node.textContent + ')' : '')
      if (node.nodeName === 'RT') under = ''
    }
  })
  return field.textContent
})()`)

/**
 * The field's text without readings and without anything in square brackets, which a card shows as a reading.
 */
const textWithoutBrackets = (client, selector) => evaluate(client, `(() => {
  const field = document.querySelector('${selector}').cloneNode(true)
  field.querySelectorAll('.popup, rt').forEach((element) => element.remove())
  return field.textContent.replace(/\\[[^\\[\\]]*\\]/g, '').replace(/\\u00A0/g, ' ')
})()`)

const japaneseCases = [
  // A line break in the field, which is not a <br>, ends a word
  ['流行[りゅうこう;h]\nそういえば[;n4]\n歌姫[うたひめ;n2,h] が', '流行(流行: りゅうこう)\nそういえば\n歌姫(歌姫: うたひめ)が'],
  ['流行[りゅうこう;h]\tそういえば[;n4]', '流行(流行: りゅうこう)\tそういえば'],
  ['a\u2003b 今日[きょう]', 'a\u2003b 今日(今日: きょう)'],
  // Numbers, percent signs and letters are part of the word
  ['2022年[にせんにじゅうにねん;h] に 100[ひゃく;o] 人[にん;a]', '2022年(2022年: にせんにじゅうにねん)に100(100: ひゃく)人(人: にん)'],
  ['50%[ごじゅっぱーせんと;n8] です', '50%(50%: ごじゅっぱーせんと)です'],
  ['５０％[ごじゅっぱーせんと;n8] です', '５０％(５０％: ごじゅっぱーせんと)です'],
  ['3.5%[さんてんごぱーせんと;h] 1,000[せん;a]', '3.5%(3.5%: さんてんごぱーせんと)1,000(1,000: せん)'],
  ['DVD[でぃーぶいでぃー;h] ＤＶＤ[でぃーぶいでぃー;h]', 'DVD(DVD: でぃーぶいでぃー)ＤＶＤ(ＤＶＤ: でぃーぶいでぃー)'],
  ['Pokémon[ぽけもん;h]', 'Pokémon(Pokémon: ぽけもん)'],
  ['10:30[じゅうじはん;h] 1/2[にぶんのいち] １，０００[せん]', '10:30(10:30: じゅうじはん)1/2(1/2: にぶんのいち)１，０００(１，０００: せん)'],
  ['20℃[にじゅうど;h]', '20℃(20℃: にじゅうど)'],
  // So are repeat marks and rare kanji
  ['金子みすゞ[かねこみすず;h]', '金子みすゞ(金子みすゞ: かねこみすず)'],
  ['すゝめ[すすめ;h] 人々[ひとびと;h]', 'すゝめ(すゝめ: すすめ)人々(人々: ひとびと)'],
  ['〆切[しめきり;h] 二〇年[にじゅうねん;h]', '〆切(〆切: しめきり)二〇年(二〇年: にじゅうねん)'],
  ['𠮟[しか;h]る', '𠮟(𠮟: しか)る'],
  // The mark of が as a character of its own, and a radical that looks like 人
  ['か\u3099く[がく;h] \u2F08[ひと;h]', 'か\u3099く(か\u3099く: がく)\u2F08(\u2F08: ひと)'],
  ['ジョン・スミス[じょんすみす;h] ｶﾞｽ[がす;h]', 'ジョン・スミス(ジョン・スミス: じょんすみす)ｶﾞｽ(ｶﾞｽ: がす)'],
  ['ｼﾞｮﾝ･ｽﾐｽ[じょんすみす;h] ジョン゠スミス[じょんすみす;h]', 'ｼﾞｮﾝ･ｽﾐｽ(ｼﾞｮﾝ･ｽﾐｽ: じょんすみす)ジョン゠スミス(ジョン゠スミス: じょんすみす)'],
  ['１０：３０[じゅうじはん;h] １／２[にぶんのいち]', '１０：３０(１０：３０: じゅうじはん)１／２(１／２: にぶんのいち)'],
  // The number of a list is not
  ['1.今日[きょう;h]は', '1.今日(今日: きょう)は'],
  // Punctuation right before a word is not
  ['今日[きょう;h]、銃弾[じゅうだん;h]', '今日(今日: きょう)、銃弾(銃弾: じゅうだん)'],
  ['...番組[ばんぐみ;h]', '...番組(番組: ばんぐみ)'],
  ['同士[どうし;a]&nbsp;番組[ばんぐみ;h]', '同士(同士: どうし)番組(番組: ばんぐみ)'],
  ['行[い,いく;h]く。明日[あした;n3]', '行(行: い)く。明日(明日: あした)'],
  ['聞[き,きく;h]いた 事[こと;o]', '聞(聞: き)いた事(事: こと)'],
  ['街[まち;n2]{Is it far?\nYes. [note]}', '街(街: まち)Is it far?\nYes. [note]'],
]

// The user's own bracket after a word stays as it is, and the words after it still get their readings
const ownBracketCases = [
  ['zh_CN', '他[note] 你[ni3;r] 好[;a]', '他[note] 你(你: nǐ) 好'],
  ['zh_TW', '他[note] 你[ni3;r] 好[;a]', '他[note] 你(你: nǐ) 好'],
  ['yue', '佢[note] 你[nei5;r] 好[;a]', '佢[note] 你(你: nei5) 好'],
]

// The field and the card have to agree on which spaces only separate words, so both are tested with these.
const fieldCases = Object.values(JSON.parse(readFileSync(join(__dirname, 'fixtures', 'japanese-syntax.json'), 'utf8'))).flat()

const spaceCases = [
  ['街[まち;n2]まで 遠[とお,とおい;h]いですか？<br>Is it far to town?', '街まで遠いですか？Is it far to town?'],
  ['街[まち;n2]まで<div>Is it <b>far</b> to <i>town</i>?</div>', '街までIs it far to town?'],
  // The space a word begins or ends with can be in another element
  ['<b>街[まち;n2]</b> 駅[えき;a]<i> を</i>', '街駅を'],
  ['<span>街[まち;n2]</span> <span>to town</span>', '街 to town'],
  ['{Is it <b>far</b> to} 街[まち;n2] を', 'Is it far to 街を'],
  // Typing two spaces in a field saves one of them as &nbsp;
  ['街[まち;n2]&nbsp; を Is it&nbsp; far', '街を Is it  far'],
  // A brace or bracket the user never closed
  ['街[まち;n2] { 今日 は いい', '街  今日 は いい'],
  ['今日[きょう;h] {笑 は {泣} です', '今日 笑 は {泣です'],
  // The user's own space, which Migaku does not write
  ['街[まち;n2]\u3000を', '街\u3000を'],
]

// A bracket that is not closed takes the next word's bracket, so its spaces are part of what shows as a reading.
const openBracketCase = ['街[まち;n2] [注 を 駅[えき;a]', '注 を 駅[えき']

const hoverCases = [
  ['ja', '歌姫[うたひめ;n2,h] が 聞[き,きく;h]いた 事[こと;o] を 説明[せつめい;h] する', { furigana: 'hover' }],
  ['zh_CN', '学习[xue2 xi2;v]一门[yi1 men2;q]语言[yu3 yan2;n]', { reading: 'hover', 'reading-type': 'pinyin', 'tone-coloring': 'no' }],
  ['zh_TW', '學習[xue2 xi2;v]一門[yi1 men2;q]語言[yu3 yan2;n]', { reading: 'hover', 'reading-type': 'pinyin', 'tone-coloring': 'no' }],
  ['yue', '學習[hok6 zaap6;v]一門[jat1 mun4;q]語言[jyu5 jin4;n]', { reading: 'hover', 'tone-coloring': 'no' }],
]

const assertHoverKeepsLayout = async (client, [language, text, settings]) => {
  await showField(client, language, text, settings)
  const layout = await evaluate(client, `(() => {
    const words = [...document.querySelectorAll('.furigana-hover, .reading-hover')]
    const measure = () => JSON.stringify([document.querySelector('.field'), ...words].map((element) => {
      const { x, y, width, height } = element.getBoundingClientRect()
      return [x, y, width, height]
    }))
    const reading = words[0].querySelector('rt')
    const before = { boxes: measure(), visibility: getComputedStyle(reading).visibility }
    words[0].classList.add('active')
    return { before, after: { boxes: measure(), visibility: getComputedStyle(reading).visibility } }
  })()`)
  assert.strictEqual(layout.before.visibility, 'hidden', `${language}: the reading should be hidden before hovering`)
  assert.strictEqual(layout.after.visibility, 'visible', `${language}: the reading should show on hover`)
  assert.strictEqual(layout.after.boxes, layout.before.boxes, `${language}: the text moves when its reading shows`)
}

const run = async () => {
  if (!chromePath) {
    console.log('↷ card readings skipped: set CHROME_PATH to Chrome or Chromium')
    return
  }
  const failures = []
  const check = async (assertion) => {
    try {
      await assertion()
    } catch (error) {
      if (error.code !== 'ERR_ASSERTION') throw error
      failures.push(error.message)
    }
  }
  await withChromePage('about:blank', async (client) => {
    for (const [text, expected] of japaneseCases) {
      await showField(client, 'ja', text, { furigana: 'yes', popup: 'yes' })
      const actual = await shownText(client)
      await check(() => assert.strictEqual(actual, expected, `${text}\n  expected ${expected}\n  shown    ${actual}`))
    }
    for (const [language, text, expected] of ownBracketCases) {
      await showField(client, language, text, { reading: 'yes', 'reading-type': 'pinyin', 'tone-coloring': 'yes' })
      const actual = await shownText(client)
      await check(() => assert.strictEqual(actual, expected, `${language}: ${text}\n  expected ${expected}\n  shown    ${actual}`))
    }
    for (const [text, expected] of [...fieldCases, ...spaceCases]) {
      await showField(client, 'ja', text, { furigana: 'yes', popup: 'yes' })
      const actual = await textWithoutBrackets(client, '.field')
      await evaluate(client, `document.querySelector('.field').innerHTML = ${JSON.stringify(expected)}`)
      const wanted = await textWithoutBrackets(client, '.field')
      await check(() => assert.strictEqual(actual, wanted, `spaces of ${text}\n  expected ${wanted}\n  shown    ${actual}`))
    }
    await showField(client, 'ja', openBracketCase[0], { furigana: 'yes', popup: 'no' })
    const reading = await evaluate(client, `[...document.querySelectorAll('.field rt')].map((rt) => rt.textContent).join('|')`)
    await check(() => assert(reading.includes(openBracketCase[1]), `${openBracketCase[0]}\n  shown    ${reading}`))
    for (const hoverCase of hoverCases) await check(() => assertHoverKeepsLayout(client, hoverCase))
  })
  if (failures.length) throw new Error(failures.join('\n'))
  console.log('✓ card readings')
}

run().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
