# C11 cell-layout v0.1. Reject fields the native frame copier cannot relocate.
.composite_value_contracts as $types |
def record($name): $types[$name].record.fields // error("no record "+$name);
def child($t):
  if $t=="bool" then null
  elif ($t|type)!="object" then error("unsupported persistent field "+($t|tostring))
  elif $t.record then $t.record.name
  elif ($t.integer or $t.float or $t.finite) then null
  else error("unsupported persistent field "+($t|tostring)) end;
def tree($name): $name, (record($name)[]|child(.[1])|select(.!=null)|tree(.));
if .status!="PASS" then error("C11 lowering failed") else . end |
if (record("Paint")|map(.[0]))!=["color","height","kind","resource","sh","sw","sx","sy","value","width","x","y"] then error("Paint ABI mismatch") else . end |
([tree("App")]|unique) as $names |
(if $types.StereoFrame then
  record("StereoFrame") as $frame |
  if ($frame | map(.[0]) == ["left","right","x1","x2","y1","y2"]) and
     all($frame[]; .[1].float.bits == 64)
  then "#define STEREO_FRAME_BYTES 48"
  else error("StereoFrame ABI mismatch") end
else empty end),
"#define ROOT_TYPE \($names|index("App"))",
"static const int layout[][128] = {",
($names[] as $n | record($n) as $fields |
 if ($fields|length)>127 then error("record too large") else . end |
 "  {"+([$fields|length]+[$fields[]|child(.[1]) as $c|if $c==null then -1 else ($names|index($c)) end]|map(tostring)|join(","))+"},"),
"};"
