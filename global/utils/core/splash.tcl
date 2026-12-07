# CBflow splash — SmartSoC logo, then centred text (what CBflow covers, RACE,
# SmartGrid, SmartGenie AI, copyright, disclaimer), shown before a GUI / dashboard opens
# (core/branding.py runs it with wish; all text comes from flow(brand,*)).
#   wish splash.tcl <logo> <secs> <title> <tagline> <domains> <race> <smartgrid> <smartgenie> <copyright> <contact> <disclaimer> <opening>
lassign $argv logo secs title tagline domains race smartgrid genie copyright contact disclaimer opening
wm withdraw .
wm overrideredirect . 1
set bg white
set W 600
. configure -background $bg -borderwidth 1 -relief solid
frame .top -background $bg
if {[catch {image create photo full -file $logo} err]} {
    label .top.logo -text "smartsoc" -font {Helvetica 20 bold} -foreground #3aa845 -background $bg
} else {
    image create photo brand
    brand copy full -subsample 2 2          ;# small logo
    label .top.logo -image brand -background $bg
}
frame .top.txt -background $bg
label .top.txt.t -text $title -font {Helvetica 15 bold} -foreground #0B1F3A -background $bg -justify center
message .top.txt.g -text $tagline -width $W -font {Helvetica 10} -foreground #333946 -background $bg -justify center
pack .top.logo -pady {0 6}
pack .top.txt.t .top.txt.g
pack .top.txt
pack .top -padx 22 -pady {16 6}
set i 0
foreach text [list $domains $race $smartgrid $genie] {
    incr i
    message .m$i -text $text -width $W -font {Helvetica 10} -foreground #333946 -background $bg -justify center
    pack .m$i -padx 22 -pady {6 0}
}
frame .rule -height 1 -background #D4DAE5
label .c  -text $copyright  -font {Helvetica 9 bold} -foreground #0B1F3A -background $bg -justify center
label .ct -text $contact    -font {Helvetica 9} -foreground #027490 -background $bg -justify center
message .d -text $disclaimer -width $W -font {Helvetica 9} -foreground #6B7280 -background $bg -justify center
label .o  -text "" -font {Helvetica 10 bold} -foreground #3aa845 -background $bg -justify center
pack .rule -padx 22 -pady 8 -fill x
pack .c -padx 22
pack .ct -padx 22
pack .d -padx 22 -pady {4 0}
pack .o -padx 22 -pady {6 14}
update idletasks
set w [winfo reqwidth .]; set h [winfo reqheight .]
wm geometry . +[expr {([winfo screenwidth .] - $w) / 2}]+[expr {([winfo screenheight .] - $h) / 3}]
wm deiconify .
raise .
proc tick {n} {
    global opening
    if {$n <= 0} { destroy .; exit 0 }
    .o configure -text "Opening $opening in $n s …"
    after 1000 [list tick [expr {$n - 1}]]
}
tick $secs
