/**
 * Opens the box with a word's reading or dictionary form on the real cards in Chrome, at the edges of the card.
 */

const assert = require('assert')
const { readFileSync } = require('fs')
const { join } = require('path')
const { chromePath, evaluate, withChromePage } = require('./headless-chrome')

const cardFile = (language, name) =>
  readFileSync(join(__dirname, '..', 'src', 'languages', language, 'card', name), 'utf8')

// Short words with long dictionary forms, so that the box is much wider than its word
const texts = {
  de: 'es[Geschwindigkeiten,pro,x] '.repeat(30),
  en: 'is[internationalization,adv] '.repeat(30),
  es: 'es[internacionalmente,adv,x] '.repeat(30),
  fr: 'il[internationalement,adv,x] '.repeat(30),
  it: 'il[internazionalmente,adv,x] '.repeat(30),
  ja: '図書館[としょかん;n2]で 本[ほん;a]を 読[よ;a]みます。 毎日[まいにち;a] 行[い;h]きます。'.repeat(6),
  pt: 'os[internacionalmente,adv,x] '.repeat(30),
  vi: 'an[internationalization,adv] '.repeat(30),
}

const screens = [
  { name: 'a phone', width: 360, height: 640, event: 'click' },
  { name: 'a small window', width: 628, height: 500, event: 'mouseenter' },
  { name: 'a wide window', width: 1280, height: 800, event: 'mouseenter' },
  // Too low for a box above or below most words, so it opens beside them
  { name: 'a very low window', width: 600, height: 100, event: 'mouseenter' },
]

// Scroll bars that take up space, as Anki on a computer can have, move the card when a box makes them appear.
const scrollBars = '::-webkit-scrollbar { width: 15px; height: 15px; }'

// Only Anki on a computer has `pycmd`. Without it, a tap opens the box instead of the mouse.
const showCard = async (client, language, { width, height, event }, { cardClass = 'migaku-card migaku-card-front', text = texts[language], furigana = 'no' } = {}) => {
  await client.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false })
  const { frameTree } = await client.send('Page.getFrameTree')
  await client.send('Page.setDocumentContent', {
    frameId: frameTree.frame.id,
    html: `<!doctype html><html><head><meta charset="utf-8">
      <style>${cardFile(language, 'styles.css')}${cardFile(language, 'support.css')}${scrollBars}</style></head>
      <body class="card"><script>window.pycmd = ${event === 'mouseenter' ? '() => {}' : 'undefined'}</script>
      <div id="qa"><div class="${cardClass}"><div class="migaku-card-content">
      <div class="field migaku-card-sentence" data-popup="yes" data-furigana="${furigana}">${text}</div></div></div>
      ${cardFile(language, 'support.html')}</div></body></html>`,
  })
}

/**
 * Opens the box of every word in turn, twice, and returns what is wrong with each.
 */
const findFaults = (client, event) => evaluate(client, `(() => {
  const page = document.documentElement
  const card = document.querySelector('.migaku-card') || page
  const words = [...document.querySelectorAll('.word')]
  const faults = []
  let split_words = 0
  let split_below = 0
  let boxes_beside = 0
  for (const [index, word] of [...words, ...words].entries()) {
    word.scrollIntoView({ block: 'center' })
    word.dispatchEvent(new Event('${event}', { bubbles: true }))
    const popup = word.querySelector('.popup')
    const box = popup.getBoundingClientRect()
    // A card can be zoomed. This is how many pixels on the screen one pixel of the card takes.
    const px = box.width / popup.offsetWidth
    const edges = card.getBoundingClientRect()
    const lines = [...word.getClientRects()].filter((line) => line.width > 0)
    if (lines.length > 1) split_words++
    const is_below = word.classList.contains('popup-direction-d')
    if (is_below && lines.length > 1) split_below++
    const is_beside = word.classList.contains('popup-direction-l') || word.classList.contains('popup-direction-r')
    // The box belongs to the start of the word, also when the word continues on the next line.
    const line = lines[0]
    const arrow = box.left + parseFloat(getComputedStyle(popup, ':after').left) * px + 10 * px
    const report = (fault) => faults.push('word ' + index + ' ' + word.querySelector(':scope > :not(.popup, .popup-hover-box)').textContent + ': ' + fault)
    if (!box.width) report('no box')
    if (is_beside) {
      boxes_beside++
      const gap = word.classList.contains('popup-direction-l') ? lines[0].left - box.right : box.left - lines[lines.length - 1].right
      if (lines.length === 1 && Math.abs(gap) > 20 * px) report('the box is ' + Math.round(gap) + 'px beside the word')
      continue
    }
    const [left_gap, right_gap] = [box.left - edges.left, edges.right - box.right]
    // A box too wide for 8px on both sides is in the middle of the card instead.
    const is_centred = left_gap >= 0 && Math.abs(left_gap - right_gap) < 1
    if (Math.min(left_gap, right_gap) < 7.5 * px && !is_centred) {
      report('the box is ' + Math.round(left_gap) + 'px from the left edge and ' + Math.round(right_gap) + 'px from the right edge')
    }
    if (arrow - 10 * px < box.left + 4.5 * px || arrow + 10 * px > Math.max(box.right - 4.5 * px, box.left + 25.5 * px)) report('the arrow is on a rounded corner')
    if (page.scrollWidth > page.clientWidth) report('the page scrolls sideways')
    if (arrow < line.left || arrow > Math.max(line.right, line.left + 16 * px)) report('the arrow is not at the word')
    if (Math.abs(is_below ? box.top - line.bottom : line.top - box.bottom) > 20 * px) report('the box is not next to the word')
    // On the way from the word to the box, the mouse has to stay on the word, or the box closes.
    for (const x of [line.left + 2, line.right - 2]) {
      if (!word.contains(document.elementFromPoint(x, is_below ? line.bottom + 4 * px : line.top - 4 * px))) report('the box closes on the way to it')
    }
  }
  return { faults, words: words.length, split_words, split_below, boxes_beside }
})()`)

const run = async () => {
  if (!chromePath) {
    console.log('↷ card popup skipped: set CHROME_PATH to Chrome or Chromium')
    return
  }
  const failures = []
  await withChromePage('about:blank', async (client) => {
    for (const language of Object.keys(texts)) {
      for (const screen of screens) {
        await showCard(client, language, screen)
        const { faults, words, boxes_beside } = await findFaults(client, screen.event)
        assert(words > 0, `${language}: the card has no words`)
        if (screen.name === 'a very low window') assert(boxes_beside > 0, `${language}: no box opens beside its word`)
        if (faults.length) failures.push(`${language} on ${screen.name}: ${faults.length} faults, such as\n  ${faults.slice(0, 3).join('\n  ')}`)
      }
    }
    await showCard(client, 'ja', screens[0], { cardClass: 'my-own-card' })
    const { faults } = await findFaults(client, screens[0].event)
    if (faults.length) failures.push(`a card with HTML of its own: ${faults.length} faults, such as\n  ${faults.slice(0, 3).join('\n  ')}`)

    // Opening a box must not move the text. This font sets "r" and "." closer together when nothing is between them.
    const inter = readFileSync(join(__dirname, '../src/languages/de/card/media/_migaku-card-inter-InterVariable.woff2')).toString('base64')
    for (const language of Object.keys(texts)) {
      await showCard(client, language, screens[1], { text: `war[${language === 'ja' ? 'わ;h' : 'sein,v,x'}]. `.repeat(40) })
      const moved = await evaluate(client, `(async () => {
        const font = await new FontFace('Inter', 'url(data:font/woff2;base64,${inter})').load()
        document.fonts.add(font)
        document.querySelector('.field').style.fontFamily = 'Inter'
        const words = [...document.querySelectorAll('.word')]
        const places = () => words.map((word) => word.getBoundingClientRect())
        const before = places()
        return words.filter((word) => {
          word.dispatchEvent(new Event('mouseenter'))
          const after = places()
          word.dispatchEvent(new Event('mouseleave'))
          return before.some(({ left, top }, index) => Math.abs(left - after[index].left) > 0.1 || Math.abs(top - after[index].top) > 0.1)
        }).length
      })()`)
      if (moved) failures.push(`${language}: ${moved} boxes move the text when they open`)
    }

    // CSS of the user's own for every div must not make the closed boxes cover the words around them.
    for (const language of Object.keys(texts)) {
      for (const screen of screens.slice(0, 2)) {
        await showCard(client, language, screen, { text: `i[${language === 'ja' ? 'い;h' : 'sein,v,x'}] `.repeat(40) })
        const covered = await evaluate(client, `(() => {
          document.head.insertAdjacentHTML('beforeend', '<style>.field div { padding: 10px; margin: 10px; border: 2px solid }</style>')
          return [...document.querySelectorAll('.word')].filter((word) => {
            word.scrollIntoView({ block: 'center' })
            const { left, top, width, height } = word.getClientRects()[0]
            return !word.contains(document.elementFromPoint(left + width / 2, top + height / 2))
          }).length
        })()`)
        if (covered) failures.push(`${language} on ${screen.name}: closed boxes cover ${covered} words`)
      }
    }

    // A short word must not make its box so narrow that the part of speech breaks into single letters.
    for (const language of Object.keys(texts).filter((name) => name !== 'ja')) {
      await showCard(client, language, screens[0], { text: texts[language].replace(/\[[^,]*/g, '[a') })
      const { lines, label } = await evaluate(client, `(() => {
        document.querySelector('.word').click()
        const range = document.createRange()
        range.selectNodeContents(document.querySelector('.popup-active .word-pos'))
        return { lines: range.getClientRects().length, label: range.toString() }
      })()`)
      assert(label, `${language}: the box names no part of speech`)
      if (lines !== 1) failures.push(`${language}: "${label}" takes ${lines} lines in the box of a short word`)
    }

    // A word with its reading above it that ends a line opens its box there, and not at the start of the next line.
    // The first line is at the top of the page, so its boxes open below.
    for (let width = 320; width <= 420; width += 20) {
      await showCard(client, 'ja', { width, height: 640, event: 'click' }, { furigana: 'yes', text: '毎日[まいにち;a] '.repeat(24) })
      await evaluate(client, `document.querySelectorAll('body, #qa, .migaku-card, .migaku-card-content').forEach((element) => {
        element.style.marginTop = element.style.paddingTop = 0
      })`)
      const { faults } = await findFaults(client, 'click')
      if (faults.length) failures.push(`readings above the words, ${width}px wide: ${faults.slice(0, 3).join('\n  ')}`)
    }

    // Several long pronunciations wrap between them.
    const ipa = 'ˌɪntɚˌnæʃənələˈzeɪʃən;ˌɪntəˌnæʃnəlaɪˈzeɪʃən;ˌɪnɚˌnæʃənələˈzeɪʃən'
    for (const language of ['en', 'vi']) {
      await showCard(client, language, screens[0], { text: `is[a,adv,${ipa}] `.repeat(30) })
      const { faults } = await findFaults(client, screens[0].event)
      if (faults.length) failures.push(`${language} with long pronunciations: ${faults.slice(0, 3).join('\n  ')}`)
      await showCard(client, language, screens[0], { text: 'is[a,,ɹɛspɑnsəbɪləti]' })
      const lines = await evaluate(client, `(() => {
        document.querySelector('.word').click()
        const pronunciation = document.querySelector('.popup-active .ipa')
        const height = pronunciation.offsetHeight
        pronunciation.style.whiteSpace = 'nowrap'
        return Math.round(height / pronunciation.offsetHeight)
      })()`)
      if (lines !== 1) failures.push(`${language}: a pronunciation breaks between its letters`)
    }

    // A box wider than the card cannot fit, but the beginning of its reading has to show.
    await showCard(client, 'ja', screens[1], { text: '国連[こくさいれんごうきょういくかがくぶんかきかん;h]' })
    const wide_box_left = await evaluate(client, `(() => {
      document.querySelector('.word').dispatchEvent(new Event('${screens[1].event}'))
      return document.querySelector('.popup-active .popup').getBoundingClientRect().left
    })()`)
    if (!(wide_box_left >= 0)) failures.push(`a box wider than the card starts at ${wide_box_left}px`)

    // Among other words too, also when its scroll bars wrap the text again.
    for (let width = 360; width <= 680; width += 20) {
      await showCard(client, 'ja', { width, height: 640, event: 'mouseenter' }, { text: `本[ほん;a]を 国連[こくさいれんごうきょういくかがくぶんかきかん;h]の ${texts.ja}` })
      const past = await evaluate(client, `(() => {
        const word = [...document.querySelectorAll('.word')].find((element) => element.textContent.startsWith('国連'))
        word.dispatchEvent(new Event('mouseenter'))
        return document.querySelector('.migaku-card').getBoundingClientRect().left - word.querySelector('.popup').getBoundingClientRect().left
      })()`)
      if (past > 1) failures.push(`a box wider than the card starts ${Math.round(past)}px before a card in a ${width}px window`)
    }

    // The user's own CSS can zoom or scale a card. The first line is at the top of the page, so its boxes open below.
    const at_top = 'body, #qa, .migaku-card, .migaku-card-content { margin-top: 0 !important; padding-top: 0 !important }'
    for (const language of Object.keys(texts)) {
      for (const css of ['.migaku-card { zoom: 1.5 }', '.migaku-card { transform: scale(0.8); transform-origin: top }']) {
        await showCard(client, language, { width: 900, height: 700, event: 'mouseenter' })
        await evaluate(client, `document.head.insertAdjacentHTML('beforeend', '<style>${css} ${at_top}</style>')`)
        const { faults } = await findFaults(client, 'mouseenter')
        if (faults.length) failures.push(`${language} with ${css}: ${faults.slice(0, 3).join('\n  ')}`)
      }
    }

    // The margin shrinks to nothing for a box about as wide as the card, which must not move past the other edge.
    await showCard(client, 'ja', screens[1], { text: '国連[こくさいれんごう;h]' })
    const reading_width = await evaluate(client, `(() => {
      document.querySelector('.word').dispatchEvent(new Event('mouseenter'))
      return Math.ceil(document.querySelector('.popup-active .popup').getBoundingClientRect().width)
    })()`)
    for (const spare of [0, 6, 16, 40]) {
      await evaluate(client, `document.querySelector('.migaku-card').style.width = '${reading_width + spare}px'`)
      const { faults } = await findFaults(client, 'mouseenter')
      if (faults.length) failures.push(`a card ${spare}px wider than the box: ${faults.join(', ')}`)
    }

    // On a card without padding, words touch its edges. The margin and the arrow have to hold there too.
    for (const side of ['left', 'right']) {
      await showCard(client, 'ja', screens[0], { text: '本[ほん;a]<br>図書館[としょかん;n2]<br>'.repeat(6) })
      await evaluate(client, `document.querySelectorAll('.migaku-card, .migaku-card *').forEach((element) => {
        if (!element.closest('.popup')) element.style.cssText += 'padding: 0; margin: 0; max-width: none; text-align: ${side}'
        // As narrow as a word can be with the arrow still at it
        if (element.matches('.word')) element.style.cssText += 'display: inline-block; width: 26px'
      })`)
      const { faults } = await findFaults(client, screens[0].event)
      if (faults.length) failures.push(`words at the ${side} edge of the card: ${faults.slice(0, 3).join('\n  ')}`)
    }

    // Each word is longer than a line, so it continues on the next one with every font. The first boxes open below.
    for (const language of Object.keys(texts)) {
      const [long, syntax] = language === 'ja' ? ['国際連合教育科学文化機関', '[こくさい;h]が '] : ['International', '[international,adj,x] ']
      const showLongWords = async (screen) => {
        await showCard(client, language, screen, { text: `${long.repeat(4)}${syntax}`.repeat(4) })
        await evaluate(client, `document.querySelector('.field').style.wordBreak = 'break-all'`)
      }
      await showLongWords(screens[0])
      const split = await findFaults(client, screens[0].event)
      assert(split.split_words > 0, `${language}: no word continues on the next line`)
      assert(split.split_below > 0, `${language}: no box opens below a word that continues on the next line`)
      if (split.faults.length) failures.push(`${language}, words on several lines: ${split.faults.slice(0, 3).join('\n  ')}`)

      // In a wide window, the same word can be on one line again.
      await client.send('Emulation.setDeviceMetricsOverride', { width: 3000, height: 640, deviceScaleFactor: 1, mobile: false })
      await evaluate(client, `document.querySelectorAll('.migaku-card, .migaku-card *').forEach((element) => {
        if (!element.closest('.popup')) element.style.maxWidth = 'none'
      })`)
      const wide = await findFaults(client, screens[0].event)
      if (wide.split_words === wide.words * 2) failures.push(`${language}: no word is on one line in a wide window`)
      if (wide.faults.length) failures.push(`${language}, words back on one line: ${wide.faults.slice(0, 3).join('\n  ')}`)

      // There is room below the first line and none below the last one.
      await showLongWords({ ...screens[0], height: 240 })
      const is_below = await evaluate(client, `(() => {
        document.querySelector('.word').click()
        return document.querySelector('.word').classList.contains('popup-direction-d')
      })()`)
      if (!is_below) failures.push(`${language}: the box of a word on several lines ignores the room below the first line`)
    }

    // When the card just fills the window, the scroll bars that a box brings change the card's width.
    for (const width of [393, 480, 600, 628, 700]) {
      await showCard(client, 'ja', { width, height: 100, event: 'mouseenter' })
      const filled = await evaluate(client, 'document.documentElement.scrollHeight')
      for (const height of [filled - 40, filled - 20, filled]) {
        await showCard(client, 'ja', { width, height, event: 'mouseenter' })
        const { faults } = await findFaults(client, 'mouseenter')
        if (faults.length) failures.push(`a ${width} by ${height} window: ${faults.slice(0, 3).join('\n  ')}`)
      }
    }

    // The same word can open its box above first and beside it after the user makes the window lower.
    await showCard(client, 'ja', screens[1])
    await findFaults(client, screens[1].event)
    const { width, height: low } = screens[3]
    await client.send('Emulation.setDeviceMetricsOverride', { width, height: low, deviceScaleFactor: 1, mobile: false })
    const lower_window = await findFaults(client, screens[3].event)
    assert(lower_window.boxes_beside > 0, 'no box opens beside its word after the window got lower')
    if (lower_window.faults.length) failures.push(`a window made lower: ${lower_window.faults.slice(0, 3).join('\n  ')}`)
  })
  if (failures.length) throw new Error(failures.join('\n'))
  console.log('✓ card popup')
}

run().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
