-- Local projects only. No shell interpolation, polling or pane input.
local project = projectOptions or { root = '/Projects', brand = 'Homelab' }
local home = os.getenv('HOME')
local root = home .. project.root
local function checkouts()
  local paths = {}
  for name, dir in pairs(project.extra or {}) do paths[name] = home .. dir end
  local r = rex.exec({ '/usr/bin/find', root, '-mindepth', '2', '-maxdepth', '2', '-name', '.git', '-print0' })
  if r and r.ok then
    for entry in r.stdout:gmatch('[^%z]+') do
      local dir, name = entry:match('^(.*/([^/]+))/%.git$')
      if name and not name:match('^%.') and not name:find('%c') and not paths[name] then
        paths[name] = dir
      end
    end
  end
  return paths
end

rex.action{
  name = project.brand:lower() .. '_project', title = 'Open Project', category = project.brand,
  args = { path = 'string?' },
  run = function(ctx, args)
    local paths, items, name = checkouts(), {}, nil
    for label, dir in pairs(paths) do
      if args.path == dir then name = label end
      items[#items + 1] = { id = label, title = label, icon = 'folder' }
    end
    if not args.path then
      assert(#items > 0, 'No Git checkouts under ' .. root)
      table.sort(items, function(a, b) return a.title < b.title end)
      name = rex.ui.pick{ title = 'Open project', items = items }
      if not name then return end
    end
    assert(name, 'Not a local checkout')
    local sessions = assert(rex.call('session.list', {}))
    local id
    for _, session in ipairs(sessions.sessions or {}) do
      if session.label == name then id = session.session_id; break end
    end
    if not id then
      local layout = rex.layout.block{
        flavor = 'com.superlogical.terminal.shell', options = { cwd = paths[name] },
      }
      local created = assert(rex.call('session.create', {
        label = name, initial_windows = { { layout = layout } },
      }))
      id = created.session_id
    end
    -- Only a person choosing the action in Rex should change the active tab.
    if ctx.origin == 'palette' or ctx.origin == 'key' then
      rex.client.queue('session.select', { session_id = id })
    end
    return { session_id = id }
  end,
}
