/**
 * Pastes into a field that is being edited on the card, in Chrome, with the editor's own script, and checks which note
 * an edit is sent for.
 */

const assert = require('assert')
const { readFileSync } = require('fs')
const { join } = require('path')
const { chromePath, evaluate, withChromePage } = require('./headless-chrome')

const script = readFileSync(join(__dirname, '..', 'src', 'inplace_editor.js'), 'utf8')
const formatted = '<!--StartFragment--><span style="color: rgb(40, 40, 50); font-size: 24px;">cha2;动词</span><!--EndFragment-->'

/**
 * Selects `selected` in the field, or puts the caret after it, pastes over it, and returns the field's HTML.
 */
const paste = (client, { field, selected, caretAfter = false, how }) => evaluate(client, `(() => {
  document.body.innerHTML = '<div class="editable-field" data-field-name="Sentence" contenteditable="true"></div>'
  const field = document.querySelector('.editable-field')
  field.innerHTML = ${JSON.stringify(field)}
  init_editable_fields()
  field.classList.add('editable-field-active')
  field.focus()
  const walker = document.createTreeWalker(field, NodeFilter.SHOW_TEXT)
  let node = walker.nextNode()
  while (!node.data.includes(${JSON.stringify(selected)})) node = walker.nextNode()
  const start = node.data.indexOf(${JSON.stringify(selected)})
  const end = start + ${selected.length}
  getSelection().setBaseAndExtent(node, ${caretAfter} ? end : start, node, end)
  ${how}
  return field.innerHTML
})()`)

const byShortcut = (html, text, extended = true) => `inplace_pasteHTML(${JSON.stringify(html)}, false, ${extended}, ${JSON.stringify(text)})`
const byBrowser = (html, text) => `
  const data = new DataTransfer()
  if (${JSON.stringify(html)}) data.setData('text/html', ${JSON.stringify(html)})
  data.setData('text/plain', ${JSON.stringify(text)})
  const event = new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true })
  if (field.dispatchEvent(event)) document.execCommand('inserthtml', false, ${JSON.stringify(html || text)})`

const run = async () => {
  if (!chromePath) {
    console.log('↷ in-place editor paste skipped: set CHROME_PATH to Chrome or Chromium')
    return
  }
  await withChromePage('about:blank', async (client) => {
    await evaluate(client, `window.$ = (selector) => ({ append() {}, each(visit) { document.querySelectorAll(selector).forEach((element) => visit.call(element)) } }); window.inplace_editor_css_path = ''; (0, eval)(${JSON.stringify(script)}); true`)
    const syntax = '我去[wo3 qu4;未知词]查[Zha1;动词]了[le5;时态助词了]'
    const fixed = syntax.replace('Zha1;动词', 'cha2;动词')

    const bold = '<b>note</b>'
    for (const by of [byShortcut, byBrowser]) {
      const over = (field, selected, html, text) => paste(client, { field, selected, how: by(html, text) })
      const after = (field, selected, html, text) => paste(client, { field, selected, caretAfter: true, how: by(html, text) })

      assert.strictEqual(await over(syntax, 'Zha1;动词', formatted, 'cha2;动词'), fixed, 'over the text in a bracket')
      assert.strictEqual(await after('查[]了', '查[', formatted, 'cha2;动词'), '查[cha2;动词]了', 'into an empty bracket')
      assert.strictEqual(await over('查[a]了', 'a', '', 'a<b'), '查[a&lt;b]了', 'plain text is not read as HTML')

      for (const text of ['xue2\nxi2;v', 'xue2\r\n\r\nxi2;v\r\n', '\n \nxue2\txi2;v\n']) {
        assert.strictEqual(await over('学习[a]了', 'a', '<p>xue2</p><p>xi2;v</p>', text), '学习[xue2 xi2;v]了', 'several lines become one')
      }
      assert.strictEqual(await after('去[wo3;v]了', 'wo3', '<span> qu4</span>', ' qu4'), '去[wo3 qu4;v]了', 'a space before the text separates two readings')
      assert.strictEqual(await after('去[qu4;v]了', '去[', '<span>wo3 </span>', 'wo3 '), '去[wo3 qu4;v]了', 'and so does one after it')
      assert.strictEqual(await after('去[wo3qu4;v]了', 'wo3', '<div> </div>', ' '), '去[wo3 qu4;v]了', 'and a space alone')

      for (const before of ['查', '2022', '50%', '20℃', 'か\u3099', '(xin chào)', "l'", 'l’', 'U.S.', '<b>查</b>', '<br>查']) {
        assert.strictEqual(await over(`${before}[zz]`, 'zz', bold, 'note'), `${before}[note]`, `${before}[: in the brackets of a word`)
      }
      for (const field of [
        'run [zz] x', '查[cha2;动词]了 zz', '查[cha2 zz', 'zz 查[cha2;动词]了', '了[le5][zz]', '[[zz]', '[zz]',
        '查<br>[zz]', '查<div>[zz]</div>', '<div>查</div><div>[zz]</div>', '<blockquote>查</blockquote>[zz]', '查<hr>[zz]', '<section>查</section>[zz]', '查<img src="b.png">[zz]',
        'はい。[zz]', '「[zz]', '：[zz]', '([zz]', '{查}[zz]',
      ]) {
        assert.match(await over(field, 'zz', bold, 'note'), /<b>note<\/b>/, `${field}: not in the brackets of a word`)
      }

      assert.match(await over('查[a]了', 'a', '<img src="a.png">', ''), /<img src="a.png">/, 'an image has no text to paste, so it stays an image')
      assert.strictEqual(await over('查[a]了', 'a', '<img src="a.png">note', 'note'), '查[<img src="a.png">note]了', 'an image keeps its place beside text')

      const lines = await evaluate(client, `performance.now()`)
      await over('查[a]了', 'a', '<p></p>', 'a' + '\n'.repeat(20000) + 'b')
      assert((await evaluate(client, `performance.now()`)) - lines < 500, 'many empty lines paste without a delay')
    }

    const onlyFiles = "const event = new ClipboardEvent('paste', { clipboardData: new DataTransfer(), bubbles: true, cancelable: true }); field.append(field.dispatchEvent(event) ? '!' : '?')"
    assert.strictEqual(await paste(client, { field: '查[a]了', selected: 'a', how: onlyFiles }), '查[a]了!', 'a paste without text is left to the browser')
    // The answer to Ctrl+V can come once the field is no longer edited, or nothing is selected any more.
    for (const left of ['field.blur()', 'getSelection().removeAllRanges()']) {
      assert.strictEqual(await paste(client, { field: '查[a]了', selected: 'a', how: `${left}; ${byShortcut('b', 'b')}` }), '查[a]了', 'nothing is pasted after leaving the field')
    }
    assert.strictEqual(
      await paste(client, { field: '查了', selected: '了', how: byShortcut('<b>x</b>', 'x', false) }), '查x', 'without formatting, when Anki asks for it',
    )

    // When the review shows the next card during an edit, the edit is still sent for the note it was made on.
    const sent = await evaluate(client, `(() => {
      const messages = []
      window.pycmd = (message) => messages.push(message)
      const show = (noteId) => {
        document.body.innerHTML = '<div class="editable-field" data-note-id="' + noteId + '" data-field-name="Front" data-content=""></div>'
        init_editable_fields()
        return document.querySelector('.editable-field')
      }
      const edit = (field) => {
        field.dispatchEvent(new MouseEvent('dblclick'))
        field.textContent = 'new'
      }
      const field = show(11)
      // Taking the last field above off the page has sent its edit too
      messages.length = 0
      edit(field)
      field.dispatchEvent(new KeyboardEvent('keydown', { key: 'F4' }))
      edit(show(11))
      show(22)
      return messages
    })()`)
    const content = Buffer.from('new').toString('base64')
    const submit = `inplace-edit-submit|11|Front|${content}|false`
    assert.deepStrictEqual(sent, [submit, `inplace-edit-syntax-remove|11|Front|${content}`, submit])
  })
  console.log('✓ in-place editor paste')
}

run().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
