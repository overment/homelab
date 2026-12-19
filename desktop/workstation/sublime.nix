{
  palette,
  name ? "Homelab Ink",
}:
let
  rule = scope: foreground: { inherit scope foreground; };
in
{
  inherit name;
  globals = with palette; {
    background = ink;
    foreground = text;
    caret = cursor;
    accent = lavender;
    line_highlight = surface;
    inherit selection;
    selection_foreground = white;
    selection_border = selection;
    inactive_selection = surface;
    find_highlight = gold;
    find_highlight_foreground = ink;
    highlight = lavender;
    gutter = ink;
    gutter_foreground = muted;
    guide = "#29282F";
    active_guide = "#51485F";
    stack_guide = selection;
    rulers = selection;
    invisibles = "#49464F";
    misspelling = coral;
    brackets_options = "underline";
    brackets_foreground = lavender;
    line_diff_added = mint;
    line_diff_modified = gold;
    line_diff_deleted = coral;
  };
  rules = with palette; [
    (rule "comment" muted)
    (rule "punctuation, keyword.operator" secondary)
    (rule "keyword.control, storage, keyword.declaration, variable.language" lavender)
    (rule "entity.name.function, variable.function, support.function" blue)
    (rule "entity.name.type, entity.name.class, support.type, support.class, entity.name.tag" cyan)
    (rule "string, markup.inserted, markup.inline.raw" mint)
    (rule "constant, constant.numeric, constant.character.escape, markup.changed" gold)
    (rule "variable.parameter, entity.other.attribute-name" secondary)
    (rule "invalid, markup.deleted" coral)
    ((rule "markup.heading, markup.bold" lavender) // { font_style = "bold"; })
    (rule "markup.underline.link" blue)
  ];
}
