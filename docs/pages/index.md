---
title: Home
description: Publish video files and live sources to Telegram livestreams from Python, with pause, playlists, loops and automatic reconnects.
template: home.html
---

<section class="hero" markdown="0">
<div class="hero-text">
<h1>Your video, live on Telegram.</h1>
<p>One call sends a file or a live source to a Telegram livestream. Pause it, skip to the next video or loop it, all on one connection.</p>
<!-- home:install -->
<p class="actions"><a class="button" href="getting-started/quickstart/">Quickstart</a><a class="button quiet" href="guides/">Guides</a></p>
</div>
<!-- home:mark -->
</section>

<!-- home:stage -->

<section class="band" markdown="0">
<div class="words">
<h2>{{ channels }} channels, one small process.</h2>
<p>Nothing is encoded again. The pictures and the sound in your file go out as they are, so a channel costs {{ cpu_one }}% of one processor core.</p>
<p>The part that reads, times and sends is written in C++ and runs outside Python's lock. Your bot keeps answering.</p>
<p><a class="button small" href="guides/performance/">Performance</a></p>
</div>
<!-- home:cost -->
</section>

<section class="band turned" markdown="0">
<!-- home:files -->
<div class="words">
<h2>Will my file work?</h2>
<p>H.264 video with AAC sound works in MP4, MOV, MKV and TS. For everything else, choose what you have and copy the command.</p>
<p>In a program, <a href="guides/files/#ask-before-you-publish">needs_transcode()</a> looks at the file for you.</p>
<p><a class="button small" href="guides/files/">Files</a></p>
</div>
</section>

<section class="board" markdown="0">
<!-- home:board -->
</section>
