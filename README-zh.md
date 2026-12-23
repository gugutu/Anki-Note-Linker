**[English](README.md) | 简体中文**

# Anki 笔记链接器

[<img src="https://devin.ai/assets/askdeepwiki.png" alt="Ask DeepWiki" height="20"/>](https://deepwiki.com/gugutu/Anki-Note-Linker)

[在 AnkiWeb 中查看](https://ankiweb.net/shared/info/1077002392)

![show0.jpg](show0.jpg)

![show.jpg](show.jpg)

![show.gif](show.gif)

您可以通过这个插件轻松地将您的Anki笔记连接在一起，形成一个相互连接的信息网络。
通过在相关笔记之间建立链接，您可以创建一个全面而有组织的知识库，反映各种概念，想法和主题之间的关系。

## 公告 📢
由于个人精力有限，我无法持续为这个插件开发新功能。未来的更新将主要集中在修复bug上。如果有人对基于此开发新功能感兴趣，欢迎提交合并请求，或开发后独立上架到Anki插件市场。

## 链接格式

`[链接标题|nidxxxxxxxxxxxxx]`

链接标题是在卡片中显示的内容。如果标题包含`[`，则需要使用`\[`进行转义

`x`是笔记的ID，由13位数字组成

您可以使用CSS选择器`.noteLink`来自定义链接的样式

## 使用方法

### 在编辑器中:

新安装用户的默认快捷键：

| 操作 | Windows/Linux | macOS |
| --- | --- | --- |
| 复制笔记 ID | `Alt+Shift+C` | `Command+Option+C` |
| 复制笔记链接 | `Alt+Shift+L` | `Command+Option+L` |
| 插入带有已复制笔记 ID 的链接 | `Alt+Shift+V` | `Command+Option+V` |
| 插入新链接 | `Alt+Shift+N` | `Command+Option+N` |
| 插入链接模板 | `Alt+Shift+T` | `Command+Option+T` |
| 在新窗口中打开当前笔记 | `Alt+Shift+W` | `Command+Option+W` |

已有用户会保留当前快捷键设置。在 macOS 上，Anki/Qt 的快捷键配置中可能会将 Command+Option 显示为 Ctrl+Alt。

#### 复制笔记ID

使用右键菜单或默认快捷键复制编辑器中当前笔记的 ID

#### 复制笔记链接

使用右键菜单或默认快捷键复制编辑器中当前笔记的链接

#### 插入带有已复制的笔记ID的链接

使用右键菜单或默认快捷键从剪贴板中的笔记 ID 和当前选定的文本生成链接

#### 插入新链接（用于添加笔记）

使用右键菜单或默认快捷键从当前选定的文本生成新链接

双击生成的链接文本可以添加相应的新笔记

#### 插入链接模板

使用右键菜单或默认快捷键从当前选定的文本生成链接模板

生成的链接模板看起来是这样：`[选定的文本|nid]`，您需要手动补充笔记ID来完成它

_提示: 若没有选中文本，使用上述操作将生成一个没有标题的链接_

#### 在新窗口中打开当前笔记

使用右键菜单或默认快捷键在新窗口中打开当前笔记

#### 在新窗口中打开链接对应的笔记

`双击链接文本`在新窗口中打开对应的笔记

### 在附加到编辑器的“链接面板/关系图面板”中:

`左键单击链接`在当前编辑器窗口中打开对应的笔记

`右键单击链接`在新的编辑器窗口中打开对应的笔记

用鼠标中键单击链接或笔记节点，或按住 `Ctrl`（macOS 上为 `Command`）单击，即可在 Anki 浏览器中打开对应的笔记。

### 在“复习界面/预览界面/全局关系图”中:

`左键单击链接`在预览器窗口中打开对应的笔记

`右键单击链接`在编辑器窗口中打开对应的笔记

用鼠标中键单击链接或笔记节点，或按住 `Ctrl`（macOS 上为 `Command`）单击，即可在 Anki 浏览器中打开对应的笔记。

Anki 浏览器列表默认隐藏链接 ID，不会修改笔记内容。如需重新显示 ID，请在插件配置中关闭“隐藏浏览器列表中的笔记链接 ID”。

### 悬停预览

在插件配置中启用“在复习和预览界面悬停链接时预览目标卡片”，即可在不离开当前卡片的情况下预览关联笔记。此功能默认关闭。

在复习或预览界面，将鼠标悬停在卡片中的笔记链接上。通过浮窗工具栏，可以切换同一笔记的不同卡片，或在编辑器、预览器和浏览器中打开笔记。取消勾选“仅显示背面”后，预览会先显示正面。浮窗会记住这一选择。在浮窗内悬停其他笔记链接，还可以打开下一层预览。

### 局部关系图

在插件配置中启用“在局部关系图中显示当前笔记的标签节点”，即可在编辑器和复习界面的关系图中显示与当前笔记相连的标签节点。单击标签节点可在浏览器中搜索该标签。

点击局部关系图右上角的齿轮，或在插件配置中打开“局部关系图设置”，可调整自动显示、标签节点、连线标题和颜色。

### 全局关系图

入口: `菜单 -> Anki Note Linker -> 全局关系图`

点击图谱工具栏的“设置”或插件配置中的“全局关系图设置”，保存后立即生效。“记住上次的搜索和筛选条件”默认关闭，开启后再次打开图谱时会恢复上次成功执行的搜索。

所有卡片均已暂停的笔记默认不会显示。勾选关系图工具栏中的“显示已暂停笔记”，再点击“搜索”，即可将其纳入图谱。

局部关系图和全局关系图可分别设置颜色。如需在连线上显示链接标题，请在对应设置中启用“在局部关系图连线上显示链接标题”或“在全局关系图连线上显示链接标题”。两项默认均关闭。图片预览和缩放设置由两种关系图共用。

如需提升关系图性能，请尝试在 Anki 设置中将显示驱动切换为“软件”（`Software`）以外的选项。

### 自定义快捷键

您可以根据自己的喜好在插件配置中自定义快捷键

如果使用快捷键时没有响应，则可能是由于快捷键冲突，请尝试更改快捷键

---
## 如何在没有此插件的情况下正确显示笔记（例如在AnkiDroid、AnkiWeb或AnkiMobile中）

此插件会自动将笔记链接呈现为桌面版Anki上的相应内容。如果没有此插件，链接将无法正确呈现，从而影响在移动设备上的使用。但是，您仍然可以恢复一些功能。

> **AnkiDroid：** 如果在新学习界面点击链接无法打开浏览器，且当前版本仍提供旧学习界面，请尝试切换回旧学习界面。

如果您已经生成了笔记链接，并且需要在没有此插件的情况下使用，则可以按以下步骤操作：

1. 在卡片模版中，给正面和背面的每个笔记字段加上`class`属性`"linkRender"`，您也可以自定义它的名称

```html
<div class="linkRender">{{问题}}</div>
<div class="linkRender">{{答案}}</div>
<!-- 如果字段已经拥有了class属性，可以使用空格将新的属性与原来的属性隔开 -->
<div class="otherClassName linkRender">{{补充}}</div>
```
2. 将以下代码复制到卡片模版中，如果您更改了代码中的`"linkRender"`属性，请同时修改以下代码中对应的文本。如果你想只渲染文本（移除 "[|nid]" 标记）而不需要链接跳转功能，请将`disableLinks`变量设置为`true`

```html
<script>
    var disableLinks = false; // 改为true将禁用链接的跳转功能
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

3. 保存卡片模板，并将您的卡片组同步到AnkiWeb

完成这些操作后，Anki会自动呈现正确的链接内容

如果您在AnkiDroid或AnkiMobile客户端上点击一个链接，将会尝试在卡片浏览器中显示相应笔记的卡片；如果您在AnkiWeb上点击一个链接，它将打开相应笔记的AnkiWeb编辑页面；如果您将`disableLinks`变量更改为`true`，则仅显示原始卡片内容，没有链接功能

---
本插件创作灵感来源于 [Obsidian](https://obsidian.md/)

本项目中使用到了以下项目：

- [pixijs](https://github.com/pixijs/pixijs)

- [d3](https://github.com/d3/d3)

- [KaTeX](https://github.com/KaTeX/KaTeX)

- [Lucide](https://lucide.dev/)

此插件的实现受到以下插件的启发：

- [link Cards Notes and Preview them in extra window](https://ankiweb.net/shared/info/1423933177)

- [hjp-linkmaster](https://ankiweb.net/shared/info/1420819673)

- [Editor Live Preview](https://ankiweb.net/shared/info/1960039667)

## 开发

开发环境与测试命令请参阅 [CONTRIBUTING.md](CONTRIBUTING.md)，项目结构和兼容性约束请参阅 [ARCHITECTURE.md](ARCHITECTURE.md)。

---
插件代码：1077002392
