-- Weather preset: Dust
-- Hot, dusty midday: dust haze ~1.5 km vis, 32C, low QNH (high density altitude).
-- Gusty easterly 15 kt. Low-vis VFR/low-level nav, degraded targeting pod / visual IDs, heavy-jet takeoff performance.
-- start_time is seconds after midnight (12:30)
start_time = 45000
weather = 
{
	["wind"] = 
	{
		["at8000"] = 
		{
			["speed"] = 18,
			["dir"] = 120,
		}, -- end of ["at8000"]
		["atGround"] = 
		{
			["speed"] = 8,
			["dir"] = 100,
		}, -- end of ["atGround"]
		["at2000"] = 
		{
			["speed"] = 13,
			["dir"] = 110,
		}, -- end of ["at2000"]
	}, -- end of ["wind"]
	["enable_fog"] = false,
	["season"] = 
	{
		["temperature"] = 32,
	}, -- end of ["season"]
	["qnh"] = 750,
	["cyclones"] = 
	{
		[1] = 
		{
			["ellipticity"] = 0.88373198124445,
			["centerZ"] = 324857.36957029,
			["rotation"] = -0.97698380988218,
			["pressure_spread"] = 861192.38861319,
			["pressure_excess"] = -242,
			["centerX"] = -193173.55255277,
		}, -- end of [1]
		[2] = 
		{
			["ellipticity"] = 0.88373198124445,
			["centerZ"] = 814209.41769351,
			["rotation"] = -0.97698380988218,
			["pressure_spread"] = 723601.76642357,
			["pressure_excess"] = 342,
			["centerX"] = -150682.55004036,
		}, -- end of [2]
		[3] = 
		{
			["ellipticity"] = 0.88373198124445,
			["centerZ"] = -14836.830672436,
			["rotation"] = -0.97698380988218,
			["pressure_spread"] = 723601.76642357,
			["pressure_excess"] = -312,
			["centerX"] = -547967.52462437,
		}, -- end of [3]
		[4] = 
		{
			["ellipticity"] = 0.88373198124445,
			["centerZ"] = 55627.412978926,
			["rotation"] = -0.97698380988218,
			["pressure_spread"] = 723601.76642357,
			["pressure_excess"] = 385,
			["centerX"] = 368650.07466473,
		}, -- end of [4]
	}, -- end of ["cyclones"]
	["dust_density"] = 1500,
	["enable_dust"] = true,
	["clouds"] = 
	{
		["thickness"] = 200,
		["density"] = 0,
		["preset"] = "Preset1",
		["base"] = 4200,
		["iprecptns"] = 0,
	}, -- end of ["clouds"]
	["atmosphere_type"] = 0,
	["groundTurbulence"] = 15.24,
	["halo"] = 
	{
		["preset"] = "auto",
	}, -- end of ["halo"]
	["type_weather"] = 0,
	["modifiedTime"] = true,
	["name"] = "414DustStorm",
	["fog"] = 
	{
		["thickness"] = 0,
		["visibility"] = 0,
	}, -- end of ["fog"]
	["visibility"] = 
	{
		["distance"] = 80000,
	}, -- end of ["visibility"]
} -- end of ["weather"]
