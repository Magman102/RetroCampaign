-- Weather preset: HighWind
-- Post-frontal: clear and cold, strong gusty northerly ~23 kt at the surface, 40 kt at 6500 ft.
-- A N/S wind is a 40-90 deg crosswind at Batumi, Kutaisi, Senaki, Sochi and Anapa. Crosswind landings, tanker in chop, gun/rocket drift.
-- start_time is seconds after midnight (10:00)
start_time = 36000
weather = 
{
	["wind"] = 
	{
		["at8000"] = 
		{
			["speed"] = 30,
			["dir"] = 330,
		}, -- end of ["at8000"]
		["atGround"] = 
		{
			["speed"] = 12,
			["dir"] = 5,
		}, -- end of ["atGround"]
		["at2000"] = 
		{
			["speed"] = 20,
			["dir"] = 350,
		}, -- end of ["at2000"]
	}, -- end of ["wind"]
	["enable_fog"] = false,
	["season"] = 
	{
		["temperature"] = 6,
	}, -- end of ["season"]
	["qnh"] = 768,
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
	["dust_density"] = 0,
	["enable_dust"] = false,
	["clouds"] = 
	{
		["thickness"] = 200,
		["density"] = 0,
		["preset"] = "Preset3",
		["base"] = 1500,
		["iprecptns"] = 0,
	}, -- end of ["clouds"]
	["atmosphere_type"] = 0,
	["groundTurbulence"] = 24.384,
	["halo"] = 
	{
		["preset"] = "auto",
	}, -- end of ["halo"]
	["type_weather"] = 0,
	["modifiedTime"] = true,
	["name"] = "414HighWind",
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
