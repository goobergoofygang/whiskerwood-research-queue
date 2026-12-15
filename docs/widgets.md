# Widget layouts

The three widgets live in `Content/Mods/ResearchQueue/`. Build them **before** running the variables script and pasting `BP_MapLoad`.
Game widgets (Arco Button Common Round, Rounded Frame With Header Icon) are in the Palette under **User Created**; icons are in `/Game/Assets/Icons`.
Names marked **(var)** need **Is Variable** ticked, and the names must match exactly: the graph looks them up by name.

## WBP_PickRow (one entry in the + list)
```
PickBtn (var)            Arco Button Common Round, root
└ customContents
  └ NameText (var)       Text, white, LibreBaskerville-Bold ~16
```

## WBP_QueueRow (one queued tech)
```
Horizontal Box
├ NameText (var)         Text, slot Size Fill, Vertical Align Center, Auto Wrap Text
├ UpBtn (var)            Arco Button Common Round, Vertical Align Center, Padding 3
│ └ customContents → Image   icons8-chevron-up-100
├ DownBtn (var)          same, icons8-chevron-down-100
└ DelBtn (var)           same, icons8-trash-can-64
```
- On each button: **Default Icon = None**, then put the icon in an Image inside `customContents`
  (the button's built-in icon slot sits off-centre because of its hidden label).
  Image: Brush Tint = the button's old Default Icon Tint, Render Transform Scale **0.6**.
- Drag and drop: in the Graph, override **OnMouseButtonDown**, **OnDragDetected** and **OnDrop**
  (My Blueprint → Functions → Override) and paste `blueprints/WBP_QueueRow_Row_*.txt` into each.

## WBP_ResearchQueue (the panel)
```
Canvas Panel
└ Size Box               slot: Position 20,100 · Size To Content · Alignment 0,0
  │                      Min Desired Width 400 · Max Desired Width 430
  └ Overlay
    ├ Image              Brush AmericanRevolutionaryPaperBg (/Game/Assets/Textures/Ui), Image Size 32×32,
    │                    Tint Hex sRGB 0D0D0BFF, slot Fill/Fill, Padding -14   ← the game's dark paper backdrop
    └ RoundedFrameWithHeaderIcon   Icon icons8-scroll-96, slot Fill/Fill
      └ MainBox (Vertical Box)
        ├ Horizontal Box            Padding Top 24 (clears the scroll icon)
        │ ├ QueueText (var)         Text, slot Fill, Vertical Align Center
        │ └ AddBtn (var)            Arco Button Common Round, customContents → Image icons8-plus-96
        ├ PickBox (var)             Size Box, Max Desired Height 600
        │ └ Scroll Box
        │   └ PickRows (var)        Vertical Box
        └ Size Box                  Max Desired Height 400
          └ Scroll Box
            └ Rows (var)            Vertical Box
```
The graph adds the panel to the viewport (Z-order 5) and shows it only while the Research Lab screen is open.
Mounting it inside the game HUD was tried and dropped: the research screen draws over the HUD.
