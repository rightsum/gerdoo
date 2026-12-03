shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_never, blend_mix;

uniform bool from_left = true;
uniform vec4 color : source_color = vec4(1.0, 0.353, 0.353, 1.0);

void fragment() {
	float x = from_left ? UV.x : 1.0 - UV.x;
	ALBEDO = color.rgb;
	ALPHA = 0.55 * (1.0 - smoothstep(0.0, 1.0, x));
}
