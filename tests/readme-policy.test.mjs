import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

for (const name of ['README.md', 'README_CN.md']) {
  test(`${name} does not embed images`, () => {
    const path = fileURLToPath(new URL(`../${name}`, import.meta.url));
    const markdown = readFileSync(path, 'utf8');
    assert.doesNotMatch(markdown, /!\[[^\]]*\]\([^)]*\)/);
    assert.doesNotMatch(markdown, /<img\b/i);
  });
}

test('git ignores raster images but keeps SVG eligible for tracking', () => {
  const path = fileURLToPath(new URL('../.gitignore', import.meta.url));
  const ignore = readFileSync(path, 'utf8');
  for (const extension of ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'ico', 'avif', 'tif', 'tiff']) {
    assert.match(ignore, new RegExp(`^\\*\\.${extension}$`, 'm'));
  }
  assert.doesNotMatch(ignore, /^\*\.svg$/m);
});

test('generated README sections name and link the current production schemes', () => {
  for (const name of ['README.md', 'README_CN.md']) {
    const path = fileURLToPath(new URL(`../${name}`, import.meta.url));
    const markdown = readFileSync(path, 'utf8');
    assert.match(markdown, /README_REPRESENTATIVES:START/);
    assert.match(markdown, /README_ADOPTION:START/);
    assert.match(markdown, /\| CKT v4 ↓ \|/);
    assert.match(markdown, /7 份布局、10 套生产双拼方案/);
    for (const id of ['10aaf1dda23f', 'cde16cd0e256', 'T2323-WSX5P-G9-M14-D1', 'T2330-COL10-M11-D1-RP75', 'FINAL_M2_D2_CGX', 'T2121-WSX4-G8-M15-NV-QR', 'T2126-QAZ7-M15-RP34-ER']) {
      assert.ok(markdown.includes(id), `${name}: missing current layout ${id}`);
    }
    assert.match(markdown, /snow_jiandao\.schema\.yaml/);
    assert.match(markdown, /snow_sanpin\.schema\.yaml/);
    for (const schema of ['landao', 'lanpin', 'hedao', 'hepin', 'liandao', 'huandao', 'zhudao', 'zhupin', 'liudao', 'chandao']) {
      assert.ok(markdown.includes(`snow_${schema}.schema.yaml`), `${name}: missing ${schema}`);
    }
    assert.doesNotMatch(markdown, /snow_(?:shenyun_shape|shenyun_tone|\w+_first)\.schema\.yaml/);
    for (const anchor of ['current-research', 'common399', 'production-layouts']) {
      assert.ok(markdown.includes(`<a id="${anchor}"></a>`), `${name}: missing ${anchor}`);
    }
    const rime = name === 'README_CN.md'
      ? 'https://gitee.com/xie-chenzhu/rime-snow-pinyin/blob/main/README_CN.md'
      : 'https://github.com/ChenZhu-Xie/rime-snow-pinyin/blob/main/README.md';
    const adoption = markdown.split('README_ADOPTION:START')[1].split('README_ADOPTION:END')[0];
    assert.equal(adoption.match(/^\| `/gm)?.length, 7);
    assert.ok(adoption.includes(rime.replace(/README(?:_CN)?\.md$/, 'reports/5500字_生产方案键频总榜.md')));
    for (const anchor of ['current-layouts', 'current-benchmark', 'research-evidence']) {
      assert.ok(markdown.includes(`${rime}#${anchor}`), `${name}: incorrect cross-repository link`);
    }
    assert.match(markdown, /^下载：/m);
    assert.match(markdown, /^\[\^common399\]:/m);
    assert.doesNotMatch(markdown, /`R9-21X21-M40-02` 已投入生产/);
    assert.doesNotMatch(markdown, /%E6%97%A0%E9%A3%9E%E9%94%AE%E9%81%93%E7%A5%9E%E9%9F%B5-%E5%8F%8C%E6%8B%BC%E7%BC%96%E7%A0%81%E6%96%B9%E6%A1%88/);
  }
});
