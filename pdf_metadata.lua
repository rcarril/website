-- Run with texlua. Inspect decoded metadata without printing private values.
local pdf = pdfe
local doc = assert(pdf.open(arg[1]), "Unreadable PDF")
local seen = {}

local function inspect(text)
    if not text then return end
    -- Match ASCII path prefixes in UTF-16 strings as well as plain strings.
    local path = text:lower():gsub("%z", ""):gsub("\\", "/")
    path = path:gsub([[https?://[^%s"'<>]+]], "")
    assert(not path:find("%f[%a]%a:/"), "Local path in PDF metadata")
    local prefixes = {"file:/", "~/", "/users/", "/home/", "/private/", "/var/folders/", "/tmp/", "/volumes/"}
    for _, prefix in ipairs(prefixes) do
        assert(not path:find(prefix, 1, true), "Local path in PDF metadata")
    end
end

local info = pdf.getinfo(doc)
if info then
    for key in pairs(pdf.dictionarytotable(info)) do
        inspect(pdf.getstring(info, key, true))
    end
end

-- Follow references once, including nested figure resources and XMP streams.
local function walk(kind, value, extra)
    if kind == 10 then  -- reference
        if not seen[extra] then
            seen[extra] = true
            walk(pdf.getfromreference(value))
        end
    elseif kind == 7 then  -- array
        for _, item in pairs(pdf.arraytotable(value)) do walk(table.unpack(item)) end
    elseif kind == 8 or kind == 9 then  -- dictionary or stream
        local dict = kind == 8 and value or extra
        for _, key in ipairs({"PTEX.FileName", "F", "UF", "URI"}) do
            inspect(pdf.getstring(dict, key, true))
        end
        if kind == 9 and pdf.getname(dict, "Type") == "Metadata" then
            inspect(assert(pdf.readwholestream(value, true)))
        end
        for _, item in pairs(pdf.dictionarytotable(dict)) do walk(table.unpack(item)) end
    end
end

walk(8, assert(pdf.getcatalog(doc), "No PDF catalog"))
pdf.close(doc)
