**English | [简体中文](README-zh.md)**

# Anki Note Linker

[<img src="https://devin.ai/assets/askdeepwiki.png" alt="Ask DeepWiki" height="20"/>](https://deepwiki.com/gugutu/Anki-Note-Linker)

[View on AnkiWeb](https://ankiweb.net/shared/info/1077002392)

![show0.jpg](show0.jpg)

![show.jpg](show.jpg)

![show.gif](show.gif)

You can easily connect your Anki notes together by this add-on, forming a web of interconnected information. 
By establishing links between relevant notes, you can create a comprehensive and organized knowledge base that reflects the relationships between various concepts, ideas, and topics.

## Announcement 📢
Due to limited personal capacity, I am unable to continuously develop new features for this add-on. Future updates will primarily focus on bug fixes. If anyone is interested in contributing new features, feel free to submit a pull request or independently listed on Anki add-on market after development.

## Link Format

`[Link Title|nidxxxxxxxxxxxxx]`

The link title is the content displayed in the card. If the title contains`[`, it needs to be escaped with`\[`

`x` is the ID of the note, consisting of 13 digits

You can customize the style of the links by using the CSS selector: `.noteLink`

## Usage

### In the editor:

Default shortcuts for new installs:

| Action | Windows/Linux | macOS |
| --- | --- | --- |
| Copy note ID | `Alt+Shift+C` | `Command+Option+C` |
| Copy note link | `Alt+Shift+L` | `Command+Option+L` |
| Insert link with copied note ID | `Alt+Shift+V` | `Command+Option+V` |
| Insert new link | `Alt+Shift+N` | `Command+Option+N` |
| Insert link template | `Alt+Shift+T` | `Command+Option+T` |
| Open current note in new window | `Alt+Shift+W` | `Command+Option+W` |

Existing users keep their current shortcut settings. On macOS, Anki/Qt may display Command+Option shortcuts as Ctrl+Alt in the configuration.

#### Copy note ID

Copy the ID of the current note in the editor by using the right-click menu or the default shortcut

#### Copy note link

Copy the link of the current note in the editor by using the right-click menu or the default shortcut

#### Insert link with copied note ID

Generate a link from the note ID in the clipboard and the currently selected text by using the right-click menu or the default shortcut

#### Insert new link

Generate a new link from the currently selected text by using the right-click menu or the default shortcut

Double-clicking the generated link text allows adding a corresponding new note

#### Insert link template

Generate a link template from the currently selected text by using the right-click menu or the default shortcut

The generated link template looks like this: `[selected text|nid]`, you need to manually complete it

_Note: If no text is selected, using the above actions will generate a link without a title_

#### Open current note in new window

Open current note in new window by using the right-click menu or the default shortcut

#### Open the note corresponding to the link

`Double click link text` to open the corresponding note in a new window

### In the "links panel / graph panel" attached to the editor:

`Left click link` to open the corresponding note in the current editor window

`Right click link` to open the corresponding note in a new editor window

`Middle-click` or `Ctrl+click` (`Command+click` on macOS) a link or note node to open the note in the Anki browser.

### In the reviewer / previewer / global graph:

`Left click link` to open the corresponding note in a previewer window

`Right click link` to open the corresponding note in an editor window

`Middle-click` or `Ctrl+click` (`Command+click` on macOS) a link or note node to open the note in the Anki browser.

The Anki browser table hides link IDs by default without changing your notes. To show the IDs again, turn off `Hide note link IDs in browser table` in the add-on configuration.

### Hover previews

To preview a linked note without leaving the current card, enable `Preview linked cards on hover in review and preview windows` in the add-on configuration. This option is off by default.

Hover over a link on a card in the reviewer or previewer. The toolbar lets you switch between the note's cards or open the note in the editor, previewer, or browser. Clear `Back side only` to see the front first. The preview remembers this choice. Hover over another link inside the popup to open a nested preview.

### Local relationship graphs

To include the current note's tags as connected nodes in the editor and reviewer graphs, enable `Show current note's tags in local graphs` in the add-on configuration. Click a tag node to search for that tag in the browser.

Click the gear in the upper-right corner of a local graph or open `Local Graph Settings` in the add-on configuration to customize panel visibility, tags, link titles, and colors.

### Global relationship graph

Entrance: `Menu -> Anki Note Linker -> Global Relationship Graph`

Open `Settings` in the graph toolbar or `Global Graph Settings` in the add-on configuration. Changes apply when saved. Enable `Remember the last search and filters` to reopen the graph with your last successful search instead of the defaults. This is off by default.

Notes whose cards are all suspended are hidden by default. Check `Display suspended notes` in the graph toolbar and click `Search` to include them.

Local and global graphs have separate color settings. To display link titles on connecting lines, enable `Show link titles on local graph edges` or `Show link titles on global graph edges` in the corresponding settings. Both options are off by default. Image previews and zoom settings are shared.

For better graph performance, try a video driver other than `Software` in Anki preferences.

### Customize shortcut keys

You can customize the shortcut keys according to your preferences in add-on configuration

If there is no response when using the shortcut key, it may be due to a shortcut key conflict. Please try changing the shortcut key

---
## How to display note links properly without this add-on (such as on AnkiDroid, AnkiWeb, or AnkiMobile clients)

This add-on automatically renders note links as corresponding content on the desktop version of Anki. Without the add-on, the links will not be rendered properly, affecting use on mobile devices. However, you can still regain some functionality.

> **AnkiDroid:** If tapping a link doesn't open the browser on the new study screen, try switching to the old study screen if your version still offers it.

If you have already generated note links and need to use them without the add-on, you can follow the steps below to get links working:

1. In the card template, add a `class` attribute `"linkRender"` to each note field on the front and back sides. You can also customize the attribute's name.

```html
<div class="linkRender">{{Front}}</div>
<div class="linkRender">{{Back}}</div>
<!-- If the field already has a class attribute, 
you can use a space to separate the new attribute from the original one -->
<div class="otherClassName linkRender">{{Addition}}</div>
```
2. Copy the following code to the end of the card template on both sides. Rename the `linkRender` attribute in the code if you changed it. Set the `disableLinks` variable to `true` if you only want the text to render (removes the "[|nid]" marker).

```html
<script>
    var disableLinks = false; // Change to true if you want to disable all link rendering for clients without add-on
    if (!window.AnkiNoteLinkerIsActive) {
        const renderLinks = _ => {
            document.querySelectorAll('.linkRender').forEach(element => { // You can rename "linkRender" on this line, but leave the "." in front
                element.innerHTML = element.innerHTML.replace(
                    /\[((?:[^\[]|\\\[)*)\|nid(\d{13})\]/g,
                    (match, title, nid) => {
                        title = title.replace(/\\\[/g, '[');
                        let link;
                        if (document.documentElement.classList.contains('iphone') || document.documentElement.classList.contains('ipad')) {
                            link = `anki://x-callback-url/search?query=nid%3a${nid}`;
                        } else try {
                            window.jsAPI ||= new AnkiDroidJS({ version: "0.0.3", developer: "github.com/gugutu" });
                            link = `javascript:window.jsAPI.ankiSearchCard(\`nid:${nid}\`)`;
                        } catch (e) {
                            link = `https://ankiuser.net/edit/${nid}' target='_blank`;
                        }
                        return disableLinks ? `${title}` : `<a href='${link}' class='noteLink'>${title}</a>`;
                    }
                );
            });
        };
        document.readyState !== 'loading' ? renderLinks() : document.addEventListener('DOMContentLoaded', renderLinks, { once: true });
    }
</script>
```

3. Save the card template and sync your deck to AnkiWeb.

After completing these operations, Anki will automatically display the correct content.

If you click a link on an AnkiDroid or AnkiMobile client, it will attempt to display the corresponding note's flashcard in the card browser; if you click a link on AnkiWeb, it will open the AnkiWeb edit page for the corresponding note. If you changed the `disableLinks` variable to `true`, then the original content of the card will be displayed without any links.

---
This add-on is inspired by [Obsidian](https://obsidian.md/)

The following projects were used in this project:

- [pixijs](https://github.com/pixijs/pixijs)

- [d3](https://github.com/d3/d3)

- [KaTeX](https://github.com/KaTeX/KaTeX)

- [Lucide](https://lucide.dev/)

The implementation of this add-on is inspired by the following add-ons:

- [link Cards Notes and Preview them in extra window](https://ankiweb.net/shared/info/1423933177)

- [hjp-linkmaster](https://ankiweb.net/shared/info/1420819673)

- [Editor Live Preview](https://ankiweb.net/shared/info/1960039667)

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and test commands, and [ARCHITECTURE.md](ARCHITECTURE.md) for project boundaries and compatibility rules.

---
Add-on code：1077002392
