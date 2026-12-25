"""
core/tool_declarations.py — every tool the language model may call.

Written in Gemini's schema style. openai_schema() converts it for Ollama and
OpenAI-compatible servers. The security tier of each tool is set in
actions/security_broker.py, never here.
"""
from __future__ import annotations

from typing import Any

TOOL_DECLARATIONS = [
    {
        "name": "open_app",
        "description": (
            "Opens any application on the computer. "
            "Use this whenever the user asks to open, launch, or start any app, "
            "website, or program. Always call this tool — never just say you opened it."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "app_name": {
                    "type": "STRING",
                    "description": "Exact name of the application (e.g. 'WhatsApp', 'Chrome', 'Spotify')"
                }
            },
            "required": ["app_name"]
        }
    },
    {
        "name": "web_search",
        "description": (
            "Searches the web. Use for ANY question about current facts, events, prices, "
            "or topics — always prefer this over guessing. "
            "Modes: 'search' (default), 'news' (latest headlines on a topic), "
            "'research' (deep comprehensive answer), 'price' (product cost lookup), "
            "'compare' (side-by-side comparison of items)."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query":  {"type": "STRING", "description": "Search query or topic"},
                "mode":   {"type": "STRING", "description": "search | news | research | price | compare"},
                "items":  {"type": "ARRAY",  "items": {"type": "STRING"}, "description": "Items to compare (compare mode)"},
                "aspect": {"type": "STRING", "description": "Comparison aspect: price | specs | reviews | features"},
            },
            "required": ["query"]
        }
    },
    {
        "name": "system_status",
        "description": (
            "Returns real-time system metrics: CPU usage, RAM, GPU load, CPU temperature, "
            "uptime, and process count. Use when the user asks about computer performance, "
            "temperature, memory, or resource usage."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        }
    },
    {
        "name": "weather_report",
        "description": "Gives the weather report to user",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "city": {"type": "STRING", "description": "City name"}
            },
            "required": ["city"]
        }
    },
    {
        "name": "send_message",
        "description": "Sends a text message via WhatsApp, Telegram, or other messaging platform.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "receiver":     {"type": "STRING", "description": "Recipient contact name"},
                "message_text": {"type": "STRING", "description": "The message to send"},
                "platform":     {"type": "STRING", "description": "Platform: WhatsApp, Telegram, etc."}
            },
            "required": ["receiver", "message_text", "platform"]
        }
    },
    {
        "name": "reminder",
        "description": "Sets a reminder, alarm or wake-up call for one time. Work out the date and time yourself.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "date":    {"type": "STRING", "description": "Date in YYYY-MM-DD format"},
                "time":    {"type": "STRING", "description": "Time in HH:MM format (24h)"},
                "message": {"type": "STRING", "description": "Reminder message text"}
            },
            "required": ["date", "time", "message"]
        }
    },
    {
        "name": "youtube_video",
        "description": (
            "Plays music, songs and videos through YouTube. Also for summarizing a video's content, "
            "getting video info, or showing trending videos."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "play | summarize | get_info | trending (default: play)"},
                "query":  {"type": "STRING", "description": "Search query for play action"},
                "save":   {"type": "BOOLEAN", "description": "Save summary to Notepad (summarize only)"},
                "region": {"type": "STRING", "description": "Country code for trending e.g. TR, US"},
                "url":    {"type": "STRING", "description": "Video URL for get_info action"},
            },
            "required": []
        }
    },
    {
        "name": "screen_process",
        "description": (
            "Captures the screen or webcam image and lets you analyze it. "
            "MUST be called when user asks what is on screen, what you see, "
            "look at camera, analyze my screen, etc. "
            "You have NO visual ability without this tool. "
            "After the image is captured it is sent directly to you — describe what you see and answer the user's question. "
            "When using camera: the live view stays open until user says close it or calls close_camera."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "angle": {"type": "STRING", "description": "'screen' to capture display, 'camera' for webcam. Default: 'screen'"},
                "text":  {"type": "STRING", "description": "The question or instruction about the captured image"}
            },
            "required": ["text"]
        }
    },
    {
        "name": "close_camera",
        "description": (
            "Closes the live camera view shown on screen. "
            "Call when user says: close camera, stop camera, turn off camera, "
            "kamerayı kapat, kapat, creepy, etc."
        ),
        "parameters": {"type": "OBJECT", "properties": {}, "required": []}
    },
    {
        "name": "computer_settings",
        "description": (
            "Controls the computer: volume, brightness, window management, keyboard shortcuts, "
            "typing text on screen, closing apps, fullscreen, dark mode, WiFi, restart, shutdown, "
            "scrolling, tab management, zoom, screenshots, lock screen, refresh/reload page. "
            "Use for ANY single computer control command."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": (
                        "Exact computer action. Use one of: "
                        "volume_set, volume_up, volume_down, mute, "
                        "brightness_set, brightness_up, brightness_down, "
                        "wifi_on, wifi_off, bluetooth_on, bluetooth_off, "
                        "open_app, close_app, screenshot, "
                        "create_file, create_folder, open_terminal, "
                        "close_tab, new_tab, switch_tab, "
                        "lock_screen, sleep, restart, shutdown, "
                        "type_text, press_key, reload_page."
                    ),
                },
                "description": {"type": "STRING", "description": "Natural language description of what to do"},
                "value": {
                    "type": "STRING",
                    "description": (
                        "Value for the action. For volume_set and brightness_set, "
                        "use an integer from 0 to 100. "
                        "For create_file/create_folder/open_app, use the requested name or path. "
                        "For type_text, use the exact text to type."
                    ),
                },
            },
            "required": []
        }
    },
    {
        "name": "browser_control",
        "description": (
            "Controls any web browser. Use for: opening websites, searching the web, "
            "clicking elements, filling forms, scrolling, screenshots, navigation, any web-based task. "
            "Simple open/search requests launch the user's own browser normally (their real profile "
            "and logged-in accounts); interactive actions (click, type, fill_form...) attach an "
            "automation browser. "
            "Always pass the 'browser' parameter when the user specifies a browser (e.g. 'open in Edge', "
            "'use Firefox', 'open Chrome'). Multiple browsers can run simultaneously."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "go_to | search | click | type | scroll | fill_form | smart_click | smart_type | get_text | get_url | press | new_tab | close_tab | screenshot | back | forward | reload | switch | list_browsers | close | close_all"},
                "browser":     {"type": "STRING", "description": "Target browser: chrome | edge | firefox | opera | operagx | brave | vivaldi | safari. Omit to use the currently active browser."},
                "url":         {"type": "STRING", "description": "URL for go_to / new_tab action"},
                "query":       {"type": "STRING", "description": "Search query for search action"},
                "engine":      {"type": "STRING", "description": "Search engine: google | bing | duckduckgo | yandex (default: google)"},
                "selector":    {"type": "STRING", "description": "CSS selector for click/type"},
                "text":        {"type": "STRING", "description": "Text to click or type"},
                "description": {"type": "STRING", "description": "Element description for smart_click/smart_type"},
                "direction":   {"type": "STRING", "description": "up | down for scroll"},
                "amount":      {"type": "INTEGER", "description": "Scroll amount in pixels (default: 500)"},
                "key":         {"type": "STRING", "description": "Key name for press action (e.g. Enter, Escape, F5)"},
                "path":        {"type": "STRING", "description": "Save path for screenshot"},
                "incognito":   {"type": "BOOLEAN", "description": "Open in private/incognito mode"},
                "clear_first": {"type": "BOOLEAN", "description": "Clear field before typing (default: true)"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "file_controller",
        "description": "Manages files and folders: list, create, open, delete, move, copy, rename, read, write, find, disk usage.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": (
                        "Use exactly one action: "
                        "list = show folder contents; "
                        "create_file = create a file; "
                        "create_folder = create a folder; "
                        "open_folder = open a folder in the file manager; "
                        "delete = delete a file/folder; "
                        "move = move; copy = copy; rename = rename; "
                        "read = read a file; write = write to a file; "
                        "find = search for files; info = get file information."
                    ),
                },
                "path":        {"type": "STRING", "description": "File/folder path or shortcut: desktop, downloads, documents, home"},
                "destination": {"type": "STRING", "description": "Destination path for move/copy"},
                "new_name":    {"type": "STRING", "description": "New name for rename"},
                "content":     {"type": "STRING", "description": "Content for create_file/write"},
                "name":        {"type": "STRING", "description": "File name to search for"},
                "extension":   {"type": "STRING", "description": "File extension to search (e.g. .pdf)"},
                "count":       {"type": "INTEGER", "description": "Number of results for largest"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "desktop_control",
        "description": "Controls the desktop: wallpaper, organize, clean, list, stats.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "wallpaper | wallpaper_url | organize | clean | list | stats | task"},
                "path":   {"type": "STRING", "description": "Image path for wallpaper"},
                "url":    {"type": "STRING", "description": "Image URL for wallpaper_url"},
                "mode":   {"type": "STRING", "description": "by_type or by_date for organize"},
                "task":   {"type": "STRING", "description": "Natural language desktop task"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "code_helper",
        "description": "Writes, edits, explains, runs, or builds code files.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "write | edit | explain | run | build | auto (default: auto)"},
                "description": {"type": "STRING", "description": "What the code should do or what change to make"},
                "language":    {"type": "STRING", "description": "Programming language (default: python)"},
                "output_path": {"type": "STRING", "description": "Where to save the file"},
                "file_path":   {"type": "STRING", "description": "Path to existing file for edit/explain/run/build"},
                "code":        {"type": "STRING", "description": "Raw code string for explain"},
                "args":        {"type": "STRING", "description": "CLI arguments for run/build"},
                "timeout":     {"type": "INTEGER", "description": "Execution timeout in seconds (default: 30)"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "list_code",
        "description": "Lists the files in the user's code workspace.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "pattern": {"type": "STRING", "description": "Optional part of a name, or a pattern such as *.py"}
            },
            "required": []
        }
    },
    {
        "name": "read_code",
        "description": "Reads a file in the code workspace, with line numbers.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {"type": "STRING", "description": "File path inside the workspace"},
                "start_line": {"type": "INTEGER", "description": "First line to show (default: 1)"}
            },
            "required": ["path"]
        }
    },
    {
        "name": "search_code",
        "description": "Finds text in every file of the code workspace.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Text to look for"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "write_code",
        "description": "Creates a file in the code workspace, or replaces all of it. Use edit_code to change part of a file.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {"type": "STRING", "description": "File path inside the workspace"},
                "content": {"type": "STRING", "description": "The complete file"}
            },
            "required": ["path", "content"]
        }
    },
    {
        "name": "write_3d_page",
        "description": "Makes a 3D web page, animation or game with Three.js and tests it. Call use_skill with build-3d-scene first.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {"type": "STRING", "description": "HTML file inside the workspace, such as solar-system/index.html"},
                "title": {"type": "STRING", "description": "Page title"},
                "text": {"type": "STRING", "description": "A few words shown on the page, such as how to play"},
                "code": {"type": "STRING", "description": "Only the JavaScript that adds things to the scene"}
            },
            "required": ["path", "code"]
        }
    },
    {
        "name": "edit_code",
        "description": "Replaces one piece of text in a workspace file. Read the file first.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {"type": "STRING", "description": "File path inside the workspace"},
                "old": {"type": "STRING", "description": "Exact text to replace, without line numbers"},
                "new": {"type": "STRING", "description": "Text to put there"},
                "replace_all": {"type": "BOOLEAN", "description": "Replace every occurrence"}
            },
            "required": ["path", "old", "new"]
        }
    },
    {
        "name": "run_command",
        "description": "Runs a shell command in the code workspace: tests, a script, git, or installing packages.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "command": {"type": "STRING", "description": "The command"},
                "timeout": {"type": "INTEGER", "description": "Seconds to wait (default: 120)"}
            },
            "required": ["command"]
        }
    },
    {
        "name": "dev_agent",
        "description": "Builds complete multi-file projects from scratch: plans, writes files, runs and fixes errors.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "description":  {"type": "STRING", "description": "What the project should do"},
                "language":     {"type": "STRING", "description": "Programming language (default: python)"},
                "project_name": {"type": "STRING", "description": "Optional project folder name"},
                "timeout":      {"type": "INTEGER", "description": "Run timeout in seconds (default: 30)"},
                "repo_path":    {"type": "STRING", "description": "Existing repository to change instead of creating a project"},
            },
            "required": ["description"]
        }
    },
    {
        "name": "computer_control",
        "description": "Direct computer control: type, click, hotkeys, scroll, move mouse, screenshots, find elements on screen.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "type | smart_type | click | double_click | right_click | hotkey | press | scroll | move | copy | paste | screenshot | wait | clear_field | focus_window | screen_find | screen_click | random_data | user_data"},
                "text":        {"type": "STRING", "description": "Text to type or paste"},
                "x":           {"type": "INTEGER", "description": "X coordinate"},
                "y":           {"type": "INTEGER", "description": "Y coordinate"},
                "keys":        {"type": "STRING", "description": "Key combination e.g. 'ctrl+c'"},
                "key":         {"type": "STRING", "description": "Single key e.g. 'enter'"},
                "direction":   {"type": "STRING", "description": "up | down | left | right"},
                "amount":      {"type": "INTEGER", "description": "Scroll amount (default: 3)"},
                "seconds":     {"type": "NUMBER",  "description": "Seconds to wait"},
                "title":       {"type": "STRING",  "description": "Window title for focus_window"},
                "description": {"type": "STRING",  "description": "Element description for screen_find/screen_click"},
                "type":        {"type": "STRING",  "description": "Data type for random_data"},
                "field":       {"type": "STRING",  "description": "Field for user_data: name|email|city"},
                "clear_first": {"type": "BOOLEAN", "description": "Clear field before typing (default: true)"},
                "path":        {"type": "STRING",  "description": "Save path for screenshot"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "game_updater",
        "description": (
            "THE ONLY tool for ANY Steam or Epic Games request. "
            "Use for: installing, downloading, updating games, listing installed games, "
            "checking download status, scheduling updates. "
            "ALWAYS call directly for any Steam/Epic/game request. "
            "NEVER use browser_control or web_search for Steam/Epic."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":    {"type": "STRING",  "description": "update | install | list | download_status | schedule | cancel_schedule | schedule_status (default: update)"},
                "platform":  {"type": "STRING",  "description": "steam | epic | both (default: both)"},
                "game_name": {"type": "STRING",  "description": "Game name (partial match supported)"},
                "app_id":    {"type": "STRING",  "description": "Steam AppID for install (optional)"},
                "hour":      {"type": "INTEGER", "description": "Hour for scheduled update 0-23 (default: 3)"},
                "minute":    {"type": "INTEGER", "description": "Minute for scheduled update 0-59 (default: 0)"},
                "shutdown_when_done": {"type": "BOOLEAN", "description": "Shut down PC when download finishes"},
            },
            "required": []
        }
    },
    {
        "name": "flight_finder",
        "description": "Searches Google Flights and speaks the best options.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "origin":      {"type": "STRING",  "description": "Departure city or airport code"},
                "destination": {"type": "STRING",  "description": "Arrival city or airport code"},
                "date":        {"type": "STRING",  "description": "Departure date (any format)"},
                "return_date": {"type": "STRING",  "description": "Return date for round trips"},
                "passengers":  {"type": "INTEGER", "description": "Number of passengers (default: 1)"},
                "cabin":       {"type": "STRING",  "description": "economy | premium | business | first"},
                "save":        {"type": "BOOLEAN", "description": "Save results to Notepad"},
            },
            "required": ["origin", "destination", "date"]
        }
    },
    {
        "name": "manage_monitor",
        "description": (
            "Add, remove, or list background monitoring topics. "
            "ROSE checks these topics once a day and alerts the user when there is a new development. "
            "Use 'add' when the user says 'monitor X', 'track X', 'follow X'. "
            "Use 'remove' when the user says 'stop monitoring X'. "
            "Use 'list' when the user asks what is being monitored. "
            "Do NOT add crypto, financial, or trading topics."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type":        "STRING",
                    "description": "add | remove | list",
                },
                "topic": {
                    "type":        "STRING",
                    "description": "Topic to monitor or stop monitoring (e.g. 'space exploration', 'AI news')",
                },
            },
            "required": ["action"],
        },
    },
    {
        "name": "shutdown_jarvis",
        "description": (
            "Shuts down the assistant completely. "
            "Call this when the user expresses intent to end the conversation, "
            "close the assistant, say goodbye, or stop Rose. "
            "The user can say this in ANY language."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        }
    },
    {
    "name": "file_processor",
    "description": (
        "Processes any file that the user has uploaded or dropped onto the interface. "
        "Use this when the user refers to an uploaded file and wants an action on it. "
        "Supports: images (describe/ocr/resize/compress/convert), "
        "PDFs (summarize/extract_text/to_word), "
        "Word docs & text files (summarize/fix/reformat/translate), "
        "CSV/Excel (analyze/stats/filter/sort/convert), "
        "JSON/XML (validate/format/analyze), "
        "code files (explain/review/fix/optimize/run/document/test), "
        "audio (transcribe/trim/convert/info), "
        "video (trim/extract_audio/extract_frame/compress/transcribe/info), "
        "archives (list/extract), "
        "presentations (summarize/extract_text). "
        "ALWAYS call this tool when a file has been uploaded and the user gives a command about it. "
        "If the user's command is ambiguous, pick the most logical action for that file type."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "file_path": {
                "type": "STRING",
                "description": "Full path to the uploaded file. Leave empty to use the currently uploaded file."
            },
            "action": {
                "type": "STRING",
                "description": (
                    "What to do with the file. Examples by type:\n"
                    "image: describe | ocr | resize | compress | convert | info\n"
                    "pdf: summarize | extract_text | to_word | info\n"
                    "docx/txt: summarize | fix | reformat | translate_hint | word_count | to_bullet\n"
                    "csv/excel: analyze | stats | filter | sort | convert | info\n"
                    "json: validate | format | analyze | to_csv\n"
                    "code: explain | review | fix | optimize | run | document | test\n"
                    "audio: transcribe | trim | convert | info\n"
                    "video: trim | extract_audio | extract_frame | compress | transcribe | info | convert\n"
                    "archive: list | extract\n"
                    "pptx: summarize | extract_text | analyze"
                )
            },
            "instruction": {
                "type": "STRING",
                "description": "Free-form instruction if action doesn't cover it. E.g. 'translate this to Turkish', 'find all email addresses'"
            },
            "format": {
                "type": "STRING",
                "description": "Target format for conversion. E.g. 'mp3', 'pdf', 'csv', 'png'"
            },
            "width":     {"type": "INTEGER", "description": "Target width for image resize"},
            "height":    {"type": "INTEGER", "description": "Target height for image resize"},
            "scale":     {"type": "NUMBER",  "description": "Scale factor for image resize (e.g. 0.5)"},
            "quality":   {"type": "INTEGER", "description": "Quality 1-100 for image/video compress"},
            "start":     {"type": "STRING",  "description": "Start time for trim: seconds or HH:MM:SS"},
            "end":       {"type": "STRING",  "description": "End time for trim: seconds or HH:MM:SS"},
            "timestamp": {"type": "STRING",  "description": "Timestamp for video frame extraction HH:MM:SS"},
            "column":    {"type": "STRING",  "description": "Column name for CSV filter/sort"},
            "value":     {"type": "STRING",  "description": "Filter value for CSV filter"},
            "condition": {"type": "STRING",  "description": "Filter condition: equals|contains|gt|lt"},
            "ascending": {"type": "BOOLEAN", "description": "Sort order for CSV sort (default: true)"},
            "save":      {"type": "BOOLEAN", "description": "Save result to file (default: true)"},
            "destination": {"type": "STRING", "description": "Output folder for archive extract"},
        },
        "required": []
    }
},
    {
        "name": "save_memory",
        "description": (
            "Save an important personal fact about the user to long-term memory. "
            "Call this silently whenever the user reveals something worth remembering: "
            "name, age, city, job, preferences, hobbies, relationships, projects, or future plans. "
            "Do NOT call for: weather, reminders, searches, or one-time commands. "
            "Do NOT announce that you are saving — just call it silently. "
            "Values must be in English regardless of the conversation language."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {
                    "type": "STRING",
                    "description": (
                        "identity — name, age, birthday, city, job, language, nationality | "
                        "preferences — favorite food/color/music/film/game/sport, hobbies | "
                        "projects — active projects, goals, things being built | "
                        "relationships — friends, family, partner, colleagues | "
                        "wishes — future plans, things to buy, travel dreams | "
                        "notes — habits, schedule, anything else worth remembering"
                    )
                },
                "key":   {"type": "STRING", "description": "Short snake_case key (e.g. name, favorite_food, sister_name)"},
                "value": {"type": "STRING", "description": "Concise value in English (e.g. Fatih, pizza, older sister)"},
            },
            "required": ["category", "key", "value"]
        }
    },

    # ── Skills, learning, knowledge and connected services ──
    {
        "name": "use_skill",
        "description": "Loads the step-by-step instructions of one of your skills. Call it first whenever a request matches a skill listed in [SKILLS].",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name": {
                    "type": "STRING",
                    "description": "Skill name from the [SKILLS] list"
                }
            },
            "required": [
                "name"
            ]
        }
    },
    {
        "name": "create_skill",
        "description": "Saves a reusable set of instructions as a new skill. Use when the user asks you to learn or remember how to do something. The user approves it first.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name": {
                    "type": "STRING",
                    "description": "Short kebab-case name"
                },
                "description": {
                    "type": "STRING",
                    "description": "What it does and when to use it"
                },
                "instructions": {
                    "type": "STRING",
                    "description": "Numbered steps in Markdown"
                }
            },
            "required": [
                "name",
                "description",
                "instructions"
            ]
        }
    },
    {
        "name": "learn_lesson",
        "description": "Records a lasting preference or correction about how you should behave. Use when the user says things like 'from now on' or 'don't do that again'.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "lesson": {
                    "type": "STRING",
                    "description": "One short instruction to yourself"
                }
            },
            "required": [
                "lesson"
            ]
        }
    },
    {
        "name": "list_skills",
        "description": "Lists code skills (calculator, unit converter, arXiv search and more) with their arguments.",
        "parameters": {
            "type": "OBJECT",
            "properties": {}
        }
    },
    {
        "name": "run_skill",
        "description": "Runs a code skill by id. Call list_skills first if you don't know the id or arguments.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "skill": {
                    "type": "STRING",
                    "description": "Skill id"
                },
                "arguments": {
                    "type": "OBJECT",
                    "description": "Named arguments for the skill"
                }
            },
            "required": [
                "skill"
            ]
        }
    },
    {
        "name": "learn_skill",
        "description": "Writes, tests and saves a new Python skill for something you can't do yet. The user approves it first.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "task_name": {
                    "type": "STRING",
                    "description": "Short name"
                },
                "task_description": {
                    "type": "STRING",
                    "description": "What the skill must do, with inputs and output"
                }
            },
            "required": [
                "task_name",
                "task_description"
            ]
        }
    },
    {
        "name": "deep_research",
        "description": "Researches a question across many web sources and the user's notes, and writes a cited report.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "The question"
                },
                "depth": {
                    "type": "INTEGER",
                    "description": "1 to 5, default 2"
                }
            },
            "required": [
                "query"
            ]
        }
    },
    {
        "name": "knowledge_search",
        "description": "Searches the user's own indexed documents.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "What to look for"
                }
            },
            "required": [
                "query"
            ]
        }
    },
    {
        "name": "recall_chats",
        "description": "Searches past conversations, archived ones too. Use it when the user refers to something from an "
                       "earlier chat or wants to continue old work. Afterwards re-read any files involved: they may have changed.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "A few words about the earlier chat"
                }
            },
            "required": [
                "query"
            ]
        }
    },
    {
        "name": "knowledge_index",
        "description": "Adds a file or folder to the user's knowledge base.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {
                    "type": "STRING",
                    "description": "File or folder path"
                }
            },
            "required": [
                "path"
            ]
        }
    },
    {
        "name": "obsidian",
        "description": "Works with the user's Obsidian notes.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "search | read | write | daily | list"
                },
                "query": {
                    "type": "STRING",
                    "description": "Search text"
                },
                "note_name": {
                    "type": "STRING",
                    "description": "Note title"
                },
                "content": {
                    "type": "STRING",
                    "description": "Text to write"
                },
                "tags": {
                    "type": "STRING",
                    "description": "Comma-separated tags"
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "daily_briefing",
        "description": "Gives the morning or evening briefing: weather, calendar, mail, tasks and news.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "kind": {
                    "type": "STRING",
                    "description": "morning | evening"
                },
                "city": {
                    "type": "STRING",
                    "description": "City for the weather"
                }
            }
        }
    },
    {
        "name": "schedule_task",
        "description": "Schedules something for you to do repeatedly, such as every morning, once at a later time, or once when the user is away from the computer (idle), which suits long or heavy jobs.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "add | list | remove"
                },
                "prompt": {
                    "type": "STRING",
                    "description": "Complete instruction to run at that time"
                },
                "schedule_type": {
                    "type": "STRING",
                    "description": "cron | interval | once | idle"
                },
                "schedule_value": {
                    "type": "STRING",
                    "description": "Cron like '30 8 * * mon-fri', seconds, or an ISO date and time. Leave out for idle"
                },
                "task_id": {
                    "type": "STRING",
                    "description": "Id to remove"
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "read_connector",
        "description": "Reads the user's own mail, calendar, meetings, messages and notes from their connected accounts.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "source": {
                    "type": "STRING",
                    "description": "gmail | calendar | notion | slack | telegram | whatsapp | discord | matrix | signal | webhook | rss | obsidian | home_assistant"
                },
                "limit": {
                    "type": "INTEGER",
                    "description": "How many items"
                }
            },
            "required": [
                "source"
            ]
        }
    },
    {
        "name": "send_connector_message",
        "description": "Sends a message via Slack, Telegram, or WhatsApp connector. Always waits for user approval (Tier 2).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "platform": {
                    "type": "STRING",
                    "description": "slack | telegram | whatsapp | discord | matrix | signal | webhook"
                },
                "target": {
                    "type": "STRING",
                    "description": "Channel ID, chat ID, or recipient phone number"
                },
                "text": {
                    "type": "STRING",
                    "description": "Message text to send"
                }
            },
            "required": [
                "platform",
                "text"
            ]
        }
    },
    {
        "name": "smart_home",
        "description": "Controls or checks things in the house: lights, fans, plugs, heating, locks and scenes.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "list | status | on | off | toggle | set | lock | unlock | open | close"
                },
                "entity": {
                    "type": "STRING",
                    "description": "Entity id such as light.kitchen, or the device name"
                },
                "value": {
                    "type": "STRING",
                    "description": "Brightness percent, temperature or position for 'set'"
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "shopping_cart",
        "description": "Keeps a shopping cart. Checkout only opens the product pages for the user to pay.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "add | remove | list | clear | checkout"
                },
                "name": {
                    "type": "STRING",
                    "description": "Item name"
                },
                "url": {
                    "type": "STRING",
                    "description": "Product link"
                },
                "price": {
                    "type": "NUMBER",
                    "description": "Unit price"
                },
                "quantity": {
                    "type": "INTEGER",
                    "description": "How many"
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "generate_image",
        "description": "Creates an image with the user's local Stable Diffusion server.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "prompt": {
                    "type": "STRING",
                    "description": "What to draw"
                },
                "width": {
                    "type": "INTEGER",
                    "description": "Pixels, default 512"
                },
                "height": {
                    "type": "INTEGER",
                    "description": "Pixels, default 512"
                }
            },
            "required": [
                "prompt"
            ]
        }
    },
    {
        "name": "ocr",
        "description": "Reads the text in an image file, or on the screen when no path is given.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {
                    "type": "STRING",
                    "description": "Image path"
                }
            }
        }
    },
    {
        "name": "mcp_tool",
        "description": "Calls a tool on a connected MCP server.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "server": {
                    "type": "STRING",
                    "description": "Server name"
                },
                "tool": {
                    "type": "STRING",
                    "description": "Tool name"
                },
                "arguments": {
                    "type": "OBJECT",
                    "description": "Tool arguments"
                }
            },
            "required": [
                "server",
                "tool"
            ]
        }
    },
    {
        "name": "list_mcp_tools",
        "description": "Lists connected MCP servers and their tools.",
        "parameters": {
            "type": "OBJECT",
            "properties": {}
        }
    },
    {
        "name": "forget_memory",
        "description": "Forgets something saved about the user.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {
                    "type": "STRING",
                    "description": "identity | preferences | projects | relationships | wishes | notes"
                },
                "key": {
                    "type": "STRING",
                    "description": "Key to forget"
                }
            },
            "required": [
                "category",
                "key"
            ]
        }
    },
    {
        "name": "sort_files",
        "description": "Sorts the files of a folder such as Downloads by what they are about. Always call plan first and show the user the plan. apply and undo need approval.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "plan | apply | undo"
                },
                "folder": {
                    "type": "STRING",
                    "description": "Folder for plan (default: downloads)"
                },
                "plan": {
                    "type": "STRING",
                    "description": "For apply: the plan's id (default: the newest plan)"
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "meeting",
        "description": "Records a meeting with this computer's microphone, then writes it down and sums it up locally. start needs approval. After start, wait for the user to say it is over.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "start | stop | status | list"
                },
                "title": {
                    "type": "STRING",
                    "description": "Name of the meeting, for start"
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "money",
        "description": "Reads a bank export (CSV or Excel) and adds up money in and out, by kind and month, with regular payments. It can't pay or change anything.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {
                    "type": "STRING",
                    "description": "Full path of the bank export"
                }
            },
            "required": [
                "path"
            ]
        }
    },
    {
        "name": "study",
        "description": "Question cards on any topic, from the user's own notes if there are some, repeated just before they are forgotten. Use it to make cards and to quiz the user.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "make | next | answer | list | remove"
                },
                "topic": {
                    "type": "STRING",
                    "description": "Topic of the cards, for make, next and remove"
                },
                "path": {
                    "type": "STRING",
                    "description": "For make: a file to use instead of the saved documents"
                },
                "count": {
                    "type": "INTEGER",
                    "description": "For make: how many cards, 1 to 20 (default: 8)"
                },
                "card": {
                    "type": "INTEGER",
                    "description": "For answer: the card's number"
                },
                "grade": {
                    "type": "STRING",
                    "description": "For answer: again (wrong) | hard | good | easy"
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "spot_tasks",
        "description": "Finds dates, flights and recipes in a text, a picture or the screen, and saves them as a calendar file or on the grocery list. Add something only after the user agreed.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "find | add_event | add_groceries | groceries | clear_groceries"
                },
                "text": {
                    "type": "STRING",
                    "description": "For find: the text. For add_groceries: the items, separated by ;"
                },
                "path": {
                    "type": "STRING",
                    "description": "For find: a picture. Without text and path it reads the screen"
                },
                "title": {
                    "type": "STRING",
                    "description": "For add_event: name of the event"
                },
                "start": {
                    "type": "STRING",
                    "description": "For add_event: 2027-01-31T18:30, or 2027-01-31 for a whole day"
                },
                "minutes": {
                    "type": "INTEGER",
                    "description": "For add_event: length (default: 60)"
                },
                "place": {
                    "type": "STRING",
                    "description": "For add_event: where"
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "activity_report",
        "description": "Says what ROSE ran lately, on which model and computer, how long it took and what failed.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "days": {
                    "type": "INTEGER",
                    "description": "How many days back (default: 7)"
                }
            }
        }
    },
]


def _lower_types(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: v.lower() if k == "type" and isinstance(v, str) else _lower_types(v) for k, v in node.items()}
    return [_lower_types(v) for v in node] if isinstance(node, list) else node


def openai_schema() -> list[dict[str, Any]]:
    return [{"type": "function", "function": _lower_types(d)} for d in TOOL_DECLARATIONS]


def tool_names() -> set[str]:
    return {d["name"] for d in TOOL_DECLARATIONS}
