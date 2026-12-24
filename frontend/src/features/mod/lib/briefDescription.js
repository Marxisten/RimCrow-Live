import DOMPurify from 'dompurify'
import { parseUnityRichText } from '../../../shared/lib/text'

function imageUrl(raw) {
  let value = String(raw || '').trim().replace(/&amp;/gi, '&').replace(/^["']|["']$/g, '')
    .replace(/^https?:\s*\/\//i, p => p.replace(/\s/g, '')).replace(/[\u200B-\u200D\uFEFF]/g, '')
    .replace(/^\{STEAM_CLAN_IMAGE\}\//i, 'https://clan.fastly.steamstatic.com/images/')
  if (value.startsWith('//')) value = 'https:' + value
  if (!/^https?:\/\//i.test(value)) return ''
  try {
    const url = new URL(value)
    if (url.username || url.password || url.hostname === 'localhost' || url.hostname === '127.0.0.1') return ''
    return url.href
  } catch { return '' }
}

function normalizeImages(text) {
  return String(text || '').replace(/\r+\n/g, '\n')
    .replace(/<img\b[^>]*>/gi, tag => {
      const template = document.createElement('template')
      template.innerHTML = tag
      const img = template.content.querySelector('img')
      const src = imageUrl(img?.getAttribute('data-src') || img?.getAttribute('src'))
      return src ? '[img]' + src + '[/img]' : ''
    })
    .replace(/\[img\]\s*([^[]*?)\s*\[\/img\]/gi, (_, src) => '[img]' + src.trim() + '[/img]')
    .replace(/!\[[^\]]*\]\((https?:\/\/[^\s)]+)\)/gi, '[img]$1[/img]')
}

function render(text, sourceUrls, allowed = null) {
  // Defer the actual URL until sanitization. The rich-text renderer escapes percent signs in URLs.
  const marker = 'data:image/gif;base64,R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=#brief-'
  const html = parseUnityRichText(normalizeImages(text), false, src => {
    const url = imageUrl(src)
    if (!url || (allowed && !allowed.has(url))) return marker + 'omitted'
    const index = sourceUrls.push(url) - 1
    return marker + 'image-' + index
  })
  return DOMPurify.sanitize(html, {
    RETURN_DOM_FRAGMENT: true, ALLOW_DATA_ATTR:false,
    ALLOWED_TAGS: ['img','a','br','div','span','strong','em','b','i','u','s','p','code','pre','blockquote',
      'ul','li','ol','table','tr','th','td','thead','tbody','h1','h2','h3','h4','h5','h6','hr','details','summary'],
    ALLOWED_ATTR: ['class','href','src','title','alt'],
  })
}

export function renderBriefDescription(source, translation, resolveRemote) {
  const original = []
  let content = render(source, original)
  const gallery = new Set(original)
  const images = translation ? [] : original
  if (translation) {
    content = render(translation, images, gallery)
    for (const url of gallery) {
      if (images.includes(url)) continue
      const img = document.createElement('img')
      img.setAttribute('src','brief-image-' + (images.push(url)-1))
      content.append(img)
    }
  }
  for (const img of content.querySelectorAll('img')) {
    const index = /(?:^|#)brief-image-(\d+)$/.exec(img.getAttribute('src') || '')?.[1]
    if (index === undefined || !images[index]) { img.remove(); continue }
    const url = resolveRemote(images[index])
    if (!url) { img.remove(); continue }
    img.setAttribute('src', url)
    img.setAttribute('loading', 'lazy')
    img.setAttribute('decoding', 'async')
    img.classList.add('cursor-zoom-in', 'block', 'max-w-full', 'h-auto', 'my-2', 'mx-auto')
  }
  for (const a of content.querySelectorAll('a')) {
    const url = a.getAttribute('href') || ''
    if (!/^https?:\/\//i.test(url)) a.removeAttribute('href')
    else a.setAttribute('rel','noreferrer noopener')
  }
  const wrapper = document.createElement('template')
  wrapper.content.append(content)
  return wrapper.innerHTML
}
