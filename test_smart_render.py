import unittest
from render_plus import render_markdown
from smart_render import sanitize, evaluate

EXAMPLE=r'''\<box border radius="lg" padding={3} gap={2}> \<svg viewBox="0 0 320 225" width="100%"> \<rect x="65" y="5" width="190" height="88" rx="5" fill="#78934d" fillOpacity=".12" stroke="#94a3b8"/> {#each [0,1,2] as i} \<path d={`M${103+i*56} 20 v60`} stroke="#648c42" strokeWidth="5"/> {#each [0,1,2] as j} \<circle cx={103+i*56} cy={20+j*30} r="3.5" fill="#ef4444"/> {/each} {/each} \<text x="160" y="107" textAnchor="middle" fontSize="11" fill="currentColor">Reference RGB image\</text> \<text x="160" y="122" textAnchor="middle" fontSize="10" fill="currentColor">Annotate once and save (u, v) coordinates\</text> \<path d="M160 130 V142 M40 142 H280 M40 142 V154 M120 142 V154 M200 142 V154 M280 142 V154" stroke="#94a3b8" fill="none"/> {#each [0,1,2,3] as i} \<rect x={5+i*80} y="154" width="70" height="48" rx="4" fill="#273c51"/> {#each [0,1,2] as j} \<path d={`M${20+i*80+j*20} 162 v30`} stroke={["#e8bd59","#69b6ac","#a5c9e8"][j]} strokeWidth="3"/> {#each [0,1,2] as k} \<circle cx={20+i*80+j*20} cy={162+k*15} r="2" fill="#ef4444"/> {/each} {/each} \<text x={40+i\*80} y="217" textAnchor="middle" fontSize="10" fill="currentColor">Algorithm {i+1}\</text> {/each} \</svg> \<caption>Automatically extract depth at identical coordinates across all four algorithms.\</caption> \</box>'''
class SmartTests(unittest.TestCase):
    def test_full_example(self):
        h=render_markdown('**Before**\n\n'+EXAMPLE+'\n\n**After**');self.assertEqual(h.count('<circle '),45);self.assertEqual(h.count('<rect '),5);self.assertIn('Algorithm 4</text>',h);self.assertIn('Raw source',h);self.assertIn('<strong>After</strong>',h);self.assertNotIn('could not be reconstructed',h)
    def test_multiline_and_html(self):
        h=render_markdown('<box>\n<svg viewBox="0 0 100 100">\n<circle cx="40" cy="40" r="20"/>\n</svg>\n<caption>Circle</caption>\n</box>');self.assertIn('<circle ',h);self.assertIn('<p class="archive-caption">Circle',h);self.assertIn('<strong>hello</strong>',render_markdown('<div><strong>hello</strong></div>'))
    def test_code_preserved(self):
        h=render_markdown('```html\n<svg><circle r="5"/></svg>\n```');self.assertNotIn('<svg>',h);self.assertIn('Copy code',h)
    def test_unsafe_tags_and_expressions(self):
        for s in ['<svg><script>alert(1)</script></svg>','<svg><foreignObject><div>test</div></foreignObject></svg>','<svg><circle r={__import__("os").system("echo BAD")}/></svg>','<svg><rect fill="url(https://example.org/a)"/></svg>','<box>{#each [0,1] as i}<script>bad</script>{/each}</box>']:
            h=render_markdown(s);self.assertIn('could not be reconstructed',h);self.assertNotIn('<script>',h);self.assertNotIn('<svg>',h)
        h=sanitize('<svg onload="alert(1)"><circle r="5" onclick="bad()" style="fill:red"/></svg>');self.assertNotIn('onload',h);self.assertNotIn('onclick',h);self.assertNotIn('style=',h)
        with self.assertRaises(ValueError):evaluate('1**1000000',{})
    def test_mermaid(self):
        h=render_markdown('```mermaid\nflowchart TD\nA[Start] --> B[Finish]\n```');self.assertIn('<svg ',h);self.assertIn('Finish',h);self.assertIn('Raw source',h)
        h=render_markdown('```mermaid\nsequenceDiagram\nA->>B: hello\n```');self.assertIn('could not be reconstructed',h)
    def test_limits(self):
        with self.assertRaises(ValueError):sanitize('<svg>'+('<circle r="1"/>'*2001)+'</svg>')
if __name__=='__main__':unittest.main()
