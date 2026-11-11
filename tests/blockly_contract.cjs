/* Headless integration contract: Blockly v13 bundle + Discrat custom definitions.
   Used only by the developer test suite; the desktop app does NOT require Node. */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');
const base = path.resolve(__dirname, '../discrat/assets');
const Blockly = require(path.join(base, 'blockly/blockly_compressed.js'));
global.Blockly = Blockly;
Object.assign(Blockly.Msg, require(path.join(base, 'blockly/en.js')));
require(path.join(base, 'blockly/blocks_compressed.js'));
const workspace = new Blockly.Workspace();
let toolbox = null;
workspace.updateToolbox = function(nextToolbox) { toolbox = nextToolbox; };
Blockly.inject = (_id, opts) => {
  toolbox = opts.toolbox;
  assert.equal(toolbox.contents.length, 2); // Beginner: Discord and Text only.
  return workspace;
};
Blockly.svgResize = () => {};
let ready = false;
let last = null;
global.document = {getElementById: () => ({style: {}, textContent: ''})};
global.window = {};
global.qt = {webChannelTransport: {}};
global.QWebChannel = function(_transport, cb) {
  cb({objects: {discratBridge: {
    ready() {ready = true;},
    changed(data) {last = JSON.parse(data);},
    failed(message) {throw new Error(message);}
  }}});
};
vm.runInThisContext(fs.readFileSync(path.join(base, 'visual_editor.js'), 'utf8'));
assert(ready, 'Qt WebChannel bridge did not initialize');
// Changing the toolbox must not clear or recreate the saved workspace.
window.Discrat.setExperience('Intermediate');
assert.equal(toolbox.contents.length, 4);
assert(!toolbox.contents.some(c => c.contents.some(b => b.type === 'discrat_member_name')));
window.Discrat.setExperience('Advanced');
assert.equal(toolbox.contents.length, 4);
assert(toolbox.contents.some(c => c.contents.some(b => b.type === 'discrat_username')));
window.Discrat.setLibrary([{id: 'a1b2c3d4e5f6', label: 'My Greeting', kind: 'text', text: 'Hi', ephemeral: false}]);
assert.equal(toolbox.contents.length, 5);
assert(Blockly.Blocks.discrat_custom_a1b2c3d4e5f6);
window.Discrat.setExperience('Beginner');
assert.equal(toolbox.contents.length, 2);
const state = JSON.parse(fs.readFileSync(0, 'utf8'));
window.Discrat.loadState(state);
const blocks = workspace.getAllBlocks();
assert(blocks.length >= 3);
assert(blocks.some(b => b.type === 'discrat_command'));
assert(blocks.some(b => b.type === 'discrat_reply'));
window.Discrat.sendState();
assert(last && last.blocks && last.blocks.blocks.length);
process.stdout.write(JSON.stringify(last));
