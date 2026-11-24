# Typst packages for the tests

`preview/cmarker/0.1.10`: Typst's package for CommonMark (MIT, Sabrina
Jewson, https://github.com/SabrinaJewson/cmarker.typ), as packages.typst.org
serves it. The tests put it into their package cache, so `markdown_to_pdf`
is tested without the network; VAF itself downloads it once like any
`@preview` package.
