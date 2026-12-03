(() => {
  'use strict';

  const { platforms, releases, channels } = window.downloadCatalog;
  const guideId = (id) => `guide-${id}`;
  const cards = document.querySelector('#platform-grid');
  const filters = document.querySelector('#platform-filters');
  const select = document.querySelector('#version-platform');
  const versions = document.querySelector('#release-list');
  const copyStatus = document.querySelector('#copy-status');
  const icons = {
    windows: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
    linux: 'M3 5h18v14H3zM7 9l3 3-3 3m6 0h4',
    android: 'M3 17v-2a9 9 0 0118 0v2H3zm3-9-2-3m14 3 2-3m-5 8h.1m-6 0h.1',
    ios: 'M10 4h8a2 2 0 012 2v13a2 2 0 01-2 2h-8m-4-4h1M3 3h7v18H3z',
    mac: 'M4 5h16v12H4zm0 12-2 3h20l-2-3',
  };

  function element(tag, css = '', content = '') {
    const node = document.createElement(tag);
    if (css) node.className = css;
    if (content) node.textContent = content;
    return node;
  }

  function anchor(label, href, css, filename) {
    const link = element('a', css, label);
    link.href = href;
    if (filename && !href.startsWith('https://')) link.download = filename;
    return link;
  }

  function platformIcon(id) {
    const wrapper = element('span', 'platform-icon');
    wrapper.setAttribute('aria-hidden', 'true');
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '1.6');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('stroke-linecap', 'round');
    const path = document.createElementNS(ns, 'path');
    path.setAttribute('d', icons[id]);
    svg.append(path);
    wrapper.append(svg);
    return wrapper;
  }

  function megabytes(bytes) {
    return new Intl.NumberFormat('en', { maximumFractionDigits: 1 }).format(bytes / 1_000_000) + ' MB';
  }

  function guideLink(id, css, label = 'Install guide') {
    return anchor(label, `#${guideId(id)}`, css);
  }

  function renderPlatform(platform) {
    const latest = releases.find((release) => release.platform === platform.id && release.latest);
    const store = channels[platform.id];
    const card = element('article', 'platform-card');
    card.dataset.platform = platform.id;
    const head = element('div', 'platform-head');
    const title = element('div');
    title.append(element('h3', '', platform.label), element('span', 'platform-meta', platform.requirements));
    head.append(platformIcon(platform.id), title);
    card.append(head, element('p', 'platform-copy', platform.summary));

    const actions = element('div', 'card-actions');
    if (latest?.url) {
      actions.append(anchor(latest.action, latest.url, 'button primary', latest.filename));
      actions.append(guideLink(platform.id, 'text-link'));
    } else if (store?.url) {
      actions.append(anchor(store.label, store.url, 'button primary'));
      actions.append(guideLink(platform.id, 'text-link'));
    } else {
      actions.append(guideLink(platform.id, 'button', 'View installation steps'));
    }
    if (latest?.url && store?.url) {
      actions.append(anchor(store.label, store.url, 'text-link'));
    }
    const status = latest?.url
      ? `${latest.version} · ${latest.kind}${latest.bytes ? ` · ${megabytes(latest.bytes)}` : ''}`
      : store?.url
        ? store.status
        : platform.unavailable;
    if (status) card.append(element('p', 'platform-meta platform-status', status));
    card.append(actions);
    return card;
  }

  function renderFilter(label, value, isDefault = false) {
    const button = element('button', '', label);
    button.type = 'button';
    button.dataset.filter = value;
    button.setAttribute('aria-pressed', String(isDefault));
    button.addEventListener('click', () => {
      for (const candidate of filters.querySelectorAll('button')) {
        candidate.setAttribute('aria-pressed', String(candidate === button));
      }
      for (const card of cards.children) {
        card.hidden = value !== 'all' && card.dataset.platform !== value;
      }
    });
    return button;
  }

  function checksumControl(hash, releaseLabel) {
    const details = element('details', 'checksum');
    const code = element('code', '', hash);
    const copy = element('button', '', 'Copy SHA-256');
    copy.type = 'button';
    copy.setAttribute('aria-label', `Copy SHA-256 for ${releaseLabel}`);
    copy.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(hash);
        copyStatus.textContent = `Copied SHA-256 for ${releaseLabel}.`;
        copy.textContent = 'Copied';
      } catch {
        const selection = window.getSelection();
        const range = document.createRange();
        range.selectNodeContents(code);
        selection.removeAllRanges();
        selection.addRange(range);
        copyStatus.textContent = 'Checksum selected. Use your device’s copy command.';
      }
    });
    details.append(element('summary', '', 'SHA-256 checksum'), code, copy);
    return details;
  }

  function renderArchive() {
    const visible = releases.filter((release) => select.value === 'all' || release.platform === select.value);
    versions.replaceChildren();
    if (!visible.length) {
      versions.append(element('p', 'release-empty', 'No version archive is available for this platform.'));
    }
    for (const release of visible) {
      const platform = platforms.find((item) => item.id === release.platform);
      const label = `${platform.label} ${release.version}`;
      const row = element('article', 'release-row');
      const title = element('div');
      title.append(element('h3', 'release-title', label), element('span', 'release-meta', release.kind));
      row.append(title);
      row.append(release.sha256 ? checksumControl(release.sha256, label) : element('span'));
      if (release.url) {
        row.append(anchor('Download', release.url, 'button', release.filename));
      } else {
        row.append(element('span', 'release-unavailable', 'Download unavailable here'));
      }
      versions.append(row);
    }
  }

  function option(label, value) {
    const item = element('option', '', label);
    item.value = value;
    return item;
  }

  filters.append(renderFilter('All platforms', 'all', true));
  select.append(option('All platforms', 'all'));
  for (const platform of platforms) {
    filters.append(renderFilter(platform.label, platform.id));
    cards.append(renderPlatform(platform));
    if (releases.some(({ platform: id }) => id === platform.id)) {
      select.append(option(platform.label, platform.id));
    }
  }
  select.addEventListener('change', renderArchive);
  renderArchive();

  function openGuide(hash) {
    const guide = /^#guide-[a-z]+$/.test(hash) && document.getElementById(hash.slice(1));
    if (guide instanceof HTMLDetailsElement) guide.open = true;
  }
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[href^="#guide-"]');
    if (link) openGuide(link.hash);
  });
  window.addEventListener('hashchange', () => openGuide(location.hash));
  openGuide(location.hash);
})();
