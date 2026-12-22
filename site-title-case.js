/* A display-only casing pass for Dolphin's website. Event records, link targets
   and form data retain their original spelling. */
(function () {
    'use strict';
    const displayToken = /(?:https?:\/\/|www\.)[^\s<>"\u3000]+|[\p{L}\d.!#$%&'*+/=?^_`{|}~-]+@[\p{L}\d-]+(?:\.[\p{L}\d-]+)+|\p{Script=Latin}[\p{Script=Latin}\p{M}]*(?:[’']\p{Script=Latin}[\p{Script=Latin}\p{M}]*)*/gu;
    const overrides = new Map(); // Future, explicitly approved display exceptions.
    function titleCase(value) {
        return value.replace(displayToken, token => {
            if (token.includes('@') || /^(?:https?:\/\/|www\.)/iu.test(token)) return token;
            const [first, ...rest] = Array.from(token);
            const word = first.toUpperCase() + rest.join('').toLowerCase();
            return overrides.get(word) ?? word;
        });
    }

    if (typeof module === 'object' && module.exports) module.exports = { titleCase };
    if (typeof document === 'undefined') return;

    const excluded = 'script,style,noscript,template,textarea,[contenteditable],pre,code,kbd,samp';
    const publicAttrs = ['title', 'alt', 'aria-label', 'placeholder'];
    const shareTitle = 'meta[property="og:title"],meta[name="twitter:title"]';
    function updateAttribute(el, key) {
        const old = el.getAttribute(key);
        if (old === null) return;
        const next = titleCase(old);
        if (next !== old) el.setAttribute(key, next);
    }
    function updateElement(el) {
        if (el.matches(shareTitle)) updateAttribute(el, 'content');
        else for (const key of publicAttrs) updateAttribute(el, key);
    }
    function updateText(text) {
        const el = text.parentElement;
        if (!el || el.closest(excluded)) return;
        const after = titleCase(text.data);
        if (after === text.data) return;
        const option = el.closest('option');
        if (option && !option.hasAttribute('value')) option.setAttribute('value', option.value);
        text.data = after;
    }
    function updateTree(root) {
        if (root.nodeType === Node.TEXT_NODE) return updateText(root);
        if (root.nodeType !== Node.ELEMENT_NODE || root.closest(excluded)) return;
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
            acceptNode(node) {
                return node.nodeType === Node.ELEMENT_NODE && node.matches(excluded)
                    ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
            }
        });
        updateElement(root);
        while (walker.nextNode()) {
            const node = walker.currentNode;
            if (node.nodeType === Node.TEXT_NODE) updateText(node);
            else updateElement(node);
        }
    }
    function start() {
        if (document.documentElement.hasAttribute('data-site-title-case')) return;
        document.documentElement.setAttribute('data-site-title-case', '');
        const css = document.createElement('style');
        css.textContent = 'html[data-site-title-case] body, html[data-site-title-case] body * { text-transform: none !important; }';
        document.head.append(css);
        const options = {
            subtree: true, childList: true, characterData: true, attributes: true,
            attributeFilter: [...publicAttrs, 'content']
        };
        const observer = new MutationObserver(records => {
            observer.disconnect();
            for (const record of records) {
                if (record.type === 'characterData') updateText(record.target);
                else if (record.type === 'attributes') updateElement(record.target);
                else for (const added of record.addedNodes) updateTree(added);
            }
            observer.observe(document.documentElement, options);
        });
        updateTree(document.documentElement);
        observer.observe(document.documentElement, options);
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
    else start();
}());
