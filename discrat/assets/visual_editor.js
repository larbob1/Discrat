/* Discrat's offline Blockly editor. Only local bundled assets are loaded. */
(function () {
  "use strict";
  let bridge = null;
  let workspace = null;
  let suspended = false;
  let previous = "";
  let debounce = null;
  let ready = false;
  let darkTheme = null;
  let lightTheme = null;
  let experience = "Beginner";
  let library = [];
  const errorNode = document.getElementById("error");

  function error(message) {
    errorNode.style.display = "block";
    errorNode.textContent = "Visual Editor could not start:\n" + message;
    if (bridge && bridge.failed) bridge.failed(String(message));
  }

  function sendChanged() {
    if (!ready || suspended || !bridge || !workspace) return;
    try {
      const raw = JSON.stringify(Blockly.serialization.workspaces.save(workspace));
      if (raw !== previous) {
        previous = raw;
        bridge.changed(raw);
      }
    } catch (exc) {
      error("Cannot serialize blocks: " + String(exc));
    }
  }

  function scheduleChanged(evt) {
    if (!evt || evt.isUiEvent || suspended) return;
    if (evt.type === Blockly.Events.FINISHED_LOADING) return;
    clearTimeout(debounce);
    debounce = setTimeout(sendChanged, 170);
  }

  function visibleToolbox() {
    const all = window.DiscratFullToolbox;
    if (!all) return {kind: "categoryToolbox", contents: []};
    const hidden = experience === "Beginner"
      ? new Set(["discrat_on_ready", "discrat_on_member_join", "discrat_welcome_channel",
          "discrat_log", "discrat_join", "discrat_username", "discrat_member_name",
          "discrat_if", "discrat_repeat", "discrat_equals", "discrat_is_admin", "math_number", "logic_boolean"])
      : experience === "Intermediate"
        ? new Set(["discrat_on_member_join", "discrat_welcome_channel", "discrat_member_name", "discrat_is_admin"])
        : new Set();
    const categories = all.contents.map(category => ({
      ...category,
      contents: category.contents.filter(block => !hidden.has(block.type) &&
        (experience === "Advanced" || !block.type.startsWith("discrat_custom_")))
    })).filter(category => category.contents.length);
    if (experience === "Advanced" && library.length) {
      categories.push({kind: "category", name: "My Blocks", colour: "#8a7fdb",
        contents: library.map(def => ({kind: "block", type: "discrat_custom_" + def.id}))});
    }
    return {kind: "categoryToolbox", contents: categories};
  }

  // This is purely a UI definition: the Python compiler independently validates
  // every custom block recipe and never executes user-provided code templates.
  function setLibrary(definitions) {
    if (!Array.isArray(definitions)) return;
    const next = [];
    for (const def of definitions) {
      if (!def || !/^[a-f0-9]{12}$/.test(def.id) || typeof def.label !== "string" ||
          !["reply", "log", "text", "join"].includes(def.kind)) continue;
      const type = "discrat_custom_" + def.id;
      let definition = {type, colour: 295, tooltip: "Custom block: " + def.label};
      if (def.kind === "reply" || def.kind === "log") {
        definition = {...definition, message0: def.label + " %1",
          args0: [{type: "input_value", name: "MESSAGE", check: "String"}],
          previousStatement: null, nextStatement: null};
      } else if (def.kind === "text") {
        definition = {...definition, message0: def.label + " %1",
          args0: [{type: "field_input", name: "TEXT", text: String(def.text || "")}], output: "String"};
      } else {
        definition = {...definition, message0: def.label + " %1 and %2",
          args0: [{type: "input_value", name: "A", check: "String"},
                  {type: "input_value", name: "B", check: "String"}], output: "String"};
      }
      Blockly.defineBlocksWithJsonArray([definition]);
      next.push(def);
    }
    library = next;
    if (workspace) workspace.updateToolbox(visibleToolbox());
  }

  function setExperience(level) {
    experience = ["Beginner", "Intermediate", "Advanced"].includes(level) ? level : "Beginner";
    if (workspace && window.DiscratFullToolbox) workspace.updateToolbox(visibleToolbox());
  }

  function start() {
    try {
      Blockly.defineBlocksWithJsonArray([
        {
          type: "discrat_command", message0: "slash command / %1", args0: [{type: "field_input", name: "NAME", text: "hello"}],
          message1: "description %1", args1: [{type: "field_input", name: "DESCRIPTION", text: "Say hello"}],
          message2: "do %1", args2: [{type: "input_statement", name: "DO"}],
          colour: 211, tooltip: "Registers a Discord slash command. Drag a Reply action inside."
        },
        {
          type: "discrat_on_ready", message0: "when bot is ready", message1: "do %1",
          args1: [{type: "input_statement", name: "DO"}], colour: 205,
          tooltip: "Actions that run after the bot connects."
        },
        {
          type: "discrat_reply", message0: "reply %1", args0: [{type: "input_value", name: "MESSAGE", check: "String"}],
          message1: "private reply %1", args1: [{type: "field_checkbox", name: "EPHEMERAL", checked: false}],
          previousStatement: null, nextStatement: null, colour: 146,
          tooltip: "Responds to the slash command; optionally visible only to the command user."
        },
        {
          type: "discrat_log", message0: "print to console %1", args0: [{type: "input_value", name: "MESSAGE", check: "String"}],
          previousStatement: null, nextStatement: null, colour: 48,
          tooltip: "Shows a message in the Bot Manager console."
        },
        {
          type: "discrat_username", message0: "command user's name", output: "String", colour: 275,
          tooltip: "The display name of the person using a slash command."
        },
        {
          type: "discrat_on_member_join", message0: "when a member joins", message1: "do %1",
          args1: [{type: "input_statement", name: "DO"}], colour: 203,
          tooltip: "Runs when a new member joins. Enable Server Members Intent in the Discord Developer Portal."
        },
        {
          type: "discrat_welcome_channel", message0: "welcome in system channel %1",
          args0: [{type: "input_value", name: "MESSAGE", check: "String"}],
          previousStatement: null, nextStatement: null, colour: 145,
          tooltip: "Sends to the server's configured system channel, if any."
        },
        {
          type: "discrat_member_name", message0: "new member's name", output: "String", colour: 275,
          tooltip: "Display name of the member who joined."
        },
        {
          type: "discrat_is_admin", message0: "command user is an administrator", output: "Boolean", colour: 192,
          tooltip: "Checks a slash command user's administrator permission."
        },
        {
          type: "discrat_equals", message0: "%1 equals %2", args0: [
            {type: "input_value", name: "A", check: "String"},
            {type: "input_value", name: "B", check: "String"}
          ], output: "Boolean", colour: 192,
          tooltip: "Compare two text values."
        },
        {
          type: "discrat_if", message0: "if %1", args0: [{type: "input_value", name: "CONDITION", check: "Boolean"}],
          message1: "do %1", args1: [{type: "input_statement", name: "DO"}],
          message2: "otherwise %1", args2: [{type: "input_statement", name: "ELSE"}],
          previousStatement: null, nextStatement: null, colour: 192,
          tooltip: "Runs one branch if the condition is true, otherwise the other."
        },
        {
          type: "discrat_repeat", message0: "repeat up to 25 times %1", args0: [
            {type: "input_value", name: "COUNT", check: "Number"}
          ], message1: "do %1", args1: [{type: "input_statement", name: "DO"}],
          previousStatement: null, nextStatement: null, colour: 192,
          tooltip: "Repeats a set of actions (maximum 25 times)."
        },
        {
          type: "discrat_join", message0: "join text %1 and %2", args0: [
            {type: "input_value", name: "A", check: "String"},
            {type: "input_value", name: "B", check: "String"}
          ], output: "String", colour: 275,
          tooltip: "Joins two pieces of text into one message."
        }
      ]);

      const toolbox = {
        kind: "categoryToolbox", contents: [
          {kind: "category", name: "Discord", colour: "#6ca8ff", contents: [
            {kind: "block", type: "discrat_command"}, {kind: "block", type: "discrat_on_ready"},
            {kind: "block", type: "discrat_on_member_join"},
            {kind: "block", type: "discrat_reply", inputs: {MESSAGE: {shadow: {type: "text", fields: {TEXT: "Hello!"}}}}},
            {kind: "block", type: "discrat_welcome_channel", inputs: {MESSAGE: {shadow: {type: "text", fields: {TEXT: "Welcome!"}}}}}
          ]},
          {kind: "category", name: "Text", colour: "#9876d2", contents: [
            {kind: "block", type: "text"},
            {kind: "block", type: "discrat_join", inputs: {
              A: {shadow: {type: "text", fields: {TEXT: "Hello "}}},
              B: {shadow: {type: "text", fields: {TEXT: "world!"}}}
            }},
            {kind: "block", type: "discrat_username"}, {kind: "block", type: "discrat_member_name"}
          ]},
          {kind: "category", name: "Utilities", colour: "#d7a158", contents: [
            {kind: "block", type: "discrat_log", inputs: {MESSAGE: {shadow: {type: "text", fields: {TEXT: "Bot ready"}}}}
          }]},
          {kind: "category", name: "Logic", colour: "#49b39f", contents: [
            {kind: "block", type: "discrat_if"},
            {kind: "block", type: "discrat_repeat", inputs: {COUNT: {shadow: {type: "math_number", fields: {NUM: 3}}}}},
            {kind: "block", type: "discrat_equals"},
            {kind: "block", type: "discrat_is_admin"},
            {kind: "block", type: "logic_boolean"},
            {kind: "block", type: "math_number"}
          ]}
        ]
      };

      // Store the full toolbox in memory. Filtering controls what can be added,
      // not what is loaded: advanced blocks already in a project are preserved.
      window.DiscratFullToolbox = toolbox;

      darkTheme = Blockly.Theme.defineTheme("discrat-dark", {
        base: Blockly.Themes.Classic,
        componentStyles: {
          workspaceBackgroundColour: "#171a20", toolboxBackgroundColour: "#222a35",
          toolboxForegroundColour: "#e5eaf1", flyoutBackgroundColour: "#272e3a",
          flyoutForegroundColour: "#e5eaf1", scrollbarColour: "#637187",
          insertionMarkerColour: "#6ca8ff"
        }
      });
      lightTheme = Blockly.Theme.defineTheme("discrat-light", {
        base: Blockly.Themes.Classic,
        componentStyles: {
          workspaceBackgroundColour: "#f3f5f8", toolboxBackgroundColour: "#edf1f7",
          toolboxForegroundColour: "#26303d", flyoutBackgroundColour: "#e0e7f1",
          flyoutForegroundColour: "#26303d", scrollbarColour: "#9aa7b8",
          insertionMarkerColour: "#2366c4"
        }
      });
      workspace = Blockly.inject("blocklyArea", {
        toolbox: visibleToolbox(), theme: darkTheme, media: "blockly/media/", trashcan: true, grid: {spacing: 20, length: 2, colour: "#343c47", snap: true},
        zoom: {controls: true, wheel: true, startScale: 0.90, maxScale: 2, minScale: 0.35, scaleSpeed: 1.12},
        move: {scrollbars: true, drag: true, wheel: false}, sounds: false
      });
      workspace.addChangeListener(scheduleChanged);
      new QWebChannel(qt.webChannelTransport, function (channel) {
        bridge = channel.objects.discratBridge;
        ready = true;
        bridge.ready("ok");
      });
    } catch (exc) {
      error(exc && exc.stack ? exc.stack : String(exc));
    }
  }

  window.Discrat = {
    setExperience: setExperience,
    setLibrary: setLibrary,
    loadState: function (state) {
      if (!workspace) return;
      clearTimeout(debounce);
      suspended = true;
      try {
        workspace.clear();
        Blockly.serialization.workspaces.load(state || {blocks: {languageVersion: 0, blocks: []}}, workspace);
        previous = JSON.stringify(Blockly.serialization.workspaces.save(workspace));
        Blockly.svgResize(workspace);
      } catch (exc) {
        error("Cannot load saved blocks: " + String(exc));
      } finally {
        suspended = false;
      }
    },
    setTheme: function (theme) {
      document.body.classList.toggle("light", theme === "Light");
      if (workspace && typeof workspace.setTheme === "function") {
        workspace.setTheme(theme === "Light" ? lightTheme : darkTheme);
      }
    },
    sendState: function () {
      // Explicit requests must deliver even if the workspace is unchanged.
      if (bridge && workspace) bridge.changed(JSON.stringify(Blockly.serialization.workspaces.save(workspace)));
    },
    isReady: function () { return ready; }
  };
  if (typeof Blockly === "undefined" || typeof QWebChannel === "undefined") {
    error("Required offline Blockly / Qt WebChannel assets are missing.");
    return;
  }
  start();
})();
