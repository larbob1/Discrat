/* Validate local Blockly can deserialize project-scoped custom blocks. */
const assert = require('assert');
const path = require('path');
const fs = require('fs');
const vm = require('vm');
const base = path.resolve(__dirname, '../discrat/assets');
const Blockly = require(path.join(base, 'blockly/blockly_compressed.js'));
global.Blockly = Blockly;
Object.assign(Blockly.Msg, require(path.join(base, 'blockly/en.js')));
require(path.join(base, 'blockly/blocks_compressed.js'));
const ws = new Blockly.Workspace();
ws.updateToolbox = () => {};
Blockly.inject = () => ws;
Blockly.svgResize = () => {};
global.document = {getElementById: () => ({style: {}, textContent: ''})};
global.window = {};
global.qt = {webChannelTransport: {}};
global.QWebChannel = (_transport, callback) => callback({objects: {discratBridge: {
  ready() {}, changed() {}, failed(text) {throw Error(text);}
}}});
vm.runInThisContext(fs.readFileSync(path.join(base, 'visual_editor.js'), 'utf8'));
const data = JSON.parse(fs.readFileSync(0, 'utf8'));
window.Discrat.setExperience('Advanced');
window.Discrat.setLibrary(data.library.blocks);
for (const entry of data.library.blocks) {
  const block = ws.newBlock('discrat_custom_' + entry.id);
  assert(block, 'Custom block did not instantiate');
  block.dispose();
}
window.Discrat.loadState(data.workspace);
assert(ws.getAllBlocks().some(b => b.type.startsWith('discrat_custom_')));
process.stdout.write(JSON.stringify(Blockly.serialization.workspaces.save(ws)));
