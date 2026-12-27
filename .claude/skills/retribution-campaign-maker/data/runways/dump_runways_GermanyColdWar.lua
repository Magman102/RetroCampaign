-- Runway dump for GermanyColdWar (retribution-campaign-maker runways.py). env.info only.
for _, ab in ipairs(world.getAirbases()) do
  local ok, rws = pcall(function() return ab:getRunways() end)
  if ok and rws then
    for _, r in ipairs(rws) do
      env.info(string.format("RWYDUMP %s|%s|%.0f|%.0f|%.1f", ab:getName(), tostring(r.Name), r.length or 0,
        r.width or 0, math.deg(r.course or 0)))
    end
  end
end
env.info("RWYDUMP_DONE")
trigger.action.outText("Runway dump done (see dcs.log)", 20)
