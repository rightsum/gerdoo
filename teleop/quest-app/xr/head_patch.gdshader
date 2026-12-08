shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_never, blend_mix;

uniform sampler2D tex : source_color, filter_linear;
uniform float fade = 0.06;
uniform float mono = 0.0;
uniform float dim = 1.0;

void fragment() {
	vec4 c = texture(tex, UV);
	float e = min(min(UV.x, 1.0 - UV.x), min(UV.y, 1.0 - UV.y));
	vec3 col = mix(c.rgb, vec3(dot(c.rgb, vec3(0.299, 0.587, 0.114))), mono);
	ALBEDO = col * dim;
	ALPHA = smoothstep(0.0, fade, e);
}
