/* =====================================================================
-- Copyright 2026
-- IMMS GmbH
-- All rights reserved
--
-- ---------------------------------------------------------------------
-- Title: Escaped Identifier
-- ---------------------------------------------------------------------
-- Author: Manuel Jirsak
-- Associated Filename: escaped_identifiers.v
-- Description:
--   This file contains two modules with some escaped identifiers, i.e.
--   identifiers containing special characters with leading backslashes
--   and expecting a space at the end of the identifier. In this file,
--   ports, wires, and instances with escaped identifiers are provided
--   as examples.
-- =====================================================================
*/

module \weirdName-- (
    input \0input[] ,
    output \:out:put
);
    wire \someWire?? ;

    (* keep *) \subModule[1] \In$tance,.-+# (
        .A(\0input[] ),
        .\Y{] (\someWire?? )
    );

    assign \:out:put = \someWire?? ;
endmodule

module \subModule[1] (
    input A,
    output \Y{]
);
    assign Y = ~A;
endmodule
